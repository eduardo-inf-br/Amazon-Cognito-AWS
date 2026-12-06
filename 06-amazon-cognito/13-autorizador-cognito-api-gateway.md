# 13. Autorizador Cognito no API Gateway REST

## 1. Título

Este capítulo configura o autorizador tradicional **Amazon Cognito User Pools** (`COGNITO_USER_POOLS`) em uma **API Gateway REST API**, associa-o a métodos e testa os resultados com Postman. O exemplo do manual permanece único: API `records`, tabela DynamoDB `Records`, rotas `/records` e `/records/{id}` e função Lambda `RecordsApiFunction`.

> **Não confundir:** este capítulo não configura o JWT authorizer nativo de **HTTP API**. São tipos de API e configurações distintos. [1] [2]

## 2. Objetivos

Ao final, você poderá criar um autorizador Cognito para uma REST API, escolher um User Pool e `Authorization` como origem do token, aplicar o autorizador a métodos públicos ou privados, selecionar o tipo de token por meio dos scopes, implantar a configuração e diagnosticar respostas `401` e `403`.

A autenticação no Gateway confirma que o token veio do User Pool e é válido para o tipo de autorização do método. A função Lambda continua responsável por regras de negócio como propriedade dos registros. Para esse exemplo, a identidade do proprietário será obtida exclusivamente da claim `sub` validada, nunca de `userId` enviado no corpo, query string ou caminho.

## 3. Pré-requisitos

Tenha uma conta AWS com permissões para consultar Cognito, criar/editar API Gateway REST API e implantar um stage. Para invocar os recursos AWS CLI, configure credenciais e região e valide-as com `aws sts get-caller-identity`. A documentação AWS CLI deve ser consultada para a versão instalada.

É necessário já possuir um Cognito User Pool na região `us-east-1` (placeholder regional deste manual), um app client apropriado para o fluxo de login e, se forem usar scopes próprios, um resource server com os scopes definidos e permitidos no app client. A REST API, seus recursos `/records` e `/records/{id}`, métodos, integrações proxy para `RecordsApiFunction` e permissões de invocação Lambda devem estar criados. Este capítulo protege métodos existentes; não pretende recriar toda a API ou a função.

Use placeholders conspícuos como `<ACCOUNT_ID>`, `<USER_POOL_ID>`, `<REST_API_ID>`, `<RESOURCE_ID>` e `<TOKEN>`. Não cole credenciais reais em comandos, exemplos ou repositórios. Confirme os runtimes Lambda atualmente suportados na documentação AWS antes de criar/atualizar uma função. Se a função do projeto usar Python 3.12, trate-o como runtime solicitado pelo projeto e verifique sua disponibilidade/suporte vigente; não presuma que um runtime continuará suportado indefinidamente.

## 4. Introdução

Um autorizador associa uma fonte de identidade da requisição a um User Pool Cognito. O cliente autentica o usuário no Cognito, recebe um token e o envia no cabeçalho `Authorization`. A REST API valida o token antes de encaminhar a requisição ao método e à integração. Para usar Cognito, cria-se um autorizador do tipo `COGNITO_USER_POOLS` e depois seleciona-se esse autorizador nos métodos escolhidos. A configuração precisa ser implantada para chegar ao stage. [1] [2]

Autorização na borda reduz chamadas sem credencial válida, mas não substitui controle de acesso a objetos. Um usuário autenticado pode ainda não ter direito a ler ou editar determinado item; a Lambda deve impor essa regra.

## 5. Conceitos

- **User Pool:** diretório que autentica usuários e emite tokens. Seu ID e região devem corresponder ao emissor (`iss`) dos tokens usados.
- **Cognito User Pools authorizer REST:** autorizador `COGNITO_USER_POOLS` de uma REST API. O campo **Token source** (`identitySource` no CLI) aponta para um cabeçalho, neste capítulo `method.request.header.Authorization`.
- **ID token e access token:** em método sem authorization scopes, o API Gateway REST trata o token recebido como **ID token** e valida a identidade. Em método com um ou mais scopes OAuth configurados, trata-o como **access token** e compara os scopes exigidos com os scopes presentes. Envie o tipo correto para cada método. [1] [2]
- **Scope:** permissão OAuth nomeada, geralmente definida em um Cognito resource server, por exemplo `records-api/records.read`. Configure o scope completo conforme criado no User Pool e permitido ao app client. Com múltiplos scopes exigidos no método, a regra documentada do Cognito authorizer REST permite a chamada se qualquer scope especificado coincidir com um scope do token. [2]
- **Claims no Lambda proxy:** para REST API com integração Lambda proxy, claims ficam em `event.requestContext.authorizer.claims`; obtenha `sub` desse mapa após o Gateway aceitar a requisição. [3]
- **Groups:** Cognito pode incluir associação de grupo na claim `cognito:groups` do token. Se uma regra de negócio usar grupos, valide a claim presente no evento e implemente a decisão na Lambda. Grupos não substituem autorização de ownership por item.
- **Público/privado:** “público” significa método sem esse autorizador (ou outro mecanismo de autenticação). “Privado” aqui significa protegido pelo Cognito; não significa que a API seja do tipo endpoint privado em VPC.
- **REST versus HTTP API:** HTTP API usa o JWT authorizer nativo configurado com issuer/audience e tem integração/configuração própria. Não é o autorizador Cognito `COGNITO_USER_POOLS` deste capítulo. [4]

## 6. Arquitetura

```mermaid
sequenceDiagram
    actor U as Cliente/Postman
    participant C as Cognito User Pool
    participant G as API Gateway REST API
    participant L as RecordsApiFunction
    participant D as DynamoDB Records
    U->>C: Autenticar usuário
    C-->>U: ID token ou access token
    U->>G: Authorization: Bearer <TOKEN>
    G->>G: Validar token e scopes do método
    alt token/método autorizado
      G->>L: Evento proxy com requestContext.authorizer.claims
      L->>L: Derivar userId exclusivamente de claims.sub
      L->>D: Operação restrita ao proprietário
      D-->>L: Resultado
      L-->>U: Resposta JSON
    else token inválido/ausente ou scope insuficiente
      G-->>U: 401/negação de autorização
    end
```

O diagrama simplifica a semântica de códigos de resposta, que pode variar conforme a configuração do método e o ponto da falha. Uma falha de autenticação Cognito costuma resultar em `401`; uma política de negócio na Lambda pode retornar `403` depois que a identidade foi autenticada.

## 7. Componentes

O fluxo usa Cognito User Pool e app client, API Gateway **REST API**, autorizador Cognito tradicional, métodos nas rotas `/records` e `/records/{id}`, Lambda `RecordsApiFunction`, DynamoDB `Records` e Postman. A tabela tem chave de partição string `userId` e chave de ordenação string `itemId`; `status-index` é um GSI opcional e não participa da validação do token.

Se `GET /records` e `POST /records` compartilham rota, configure autorização por método HTTP, não apenas por caminho. O mesmo vale para os métodos de `/records/{id}`.

## 8. Requisitos

Defina a matriz de acesso antes de alterar métodos. Um laboratório simples pode proteger todos os métodos com ID token, deixando scopes vazios. Uma configuração OAuth com scopes pode exigir, por exemplo, `records-api/records.read` em `GET` e `records-api/records.write` em `POST`, `PUT` ou `DELETE`, desde que os scopes existam e possam ser solicitados pelo app client.

Não misture silenciosamente os modelos: um método sem scopes espera ID token; ao adicionar scopes passa a esperar access token. Se uma rota deveria ser pública, confirme explicitamente que isso é intencional e considere controles adicionais como throttling e validação de entrada. CORS, quando necessário para clientes de navegador, não autoriza chamadas e não dispensa o token.

## 9. Preparação

Defina variáveis locais para evitar repetir valores. Os comandos abaixo são Bash e não criam recursos de API ou Cognito; representam um autorizador e recursos já existentes.

```bash
export AWS_REGION="us-east-1"
export REST_API_ID="<REST_API_ID>"
export USER_POOL_ID="<USER_POOL_ID>"
export ACCOUNT_ID="<ACCOUNT_ID>"
export STAGE="<STAGE_NAME>"
```

Confirme conta/perfil e o User Pool:

```bash
aws sts get-caller-identity --region "$AWS_REGION"
aws cognito-idp describe-user-pool \
  --user-pool-id "$USER_POOL_ID" \
  --region "$AWS_REGION" \
  --query 'UserPool.{Id:Id,Name:Name,Status:Status}'
```

Resultado esperado: identidade da conta/role correta e dados do pool esperado. Erro `ResourceNotFoundException` costuma indicar ID/região incorretos; confira o ARN/issuer e use a mesma região do pool. `AccessDenied` requer ajuste das permissões da identidade CLI.

Obtenha o ARN do User Pool de forma determinística:

```bash
export USER_POOL_ARN="arn:aws:cognito-idp:${AWS_REGION}:${ACCOUNT_ID}:userpool/${USER_POOL_ID}"
```

Consulte API e recursos existentes:

```bash
aws apigateway get-rest-api --rest-api-id "$REST_API_ID" --region "$AWS_REGION"
aws apigateway get-resources --rest-api-id "$REST_API_ID" \
  --region "$AWS_REGION" --output table
```

Anote os IDs do recurso `/records` e `/records/{id}` e confirme os métodos esperados. O formato do ARN usa conta, região e ID reais da sua própria conta; mantenha-os fora de documentação pública.

## 10. Instalação

Não há pacote local a instalar para habilitar um autorizador Cognito no API Gateway. Use AWS CLI v2 configurada ou o console AWS. Para testar chamadas, instale/abra Postman segundo a documentação do fornecedor. A função Lambda precisa de seu próprio pacote/dependências conforme o restante do projeto, mas isso não é alterado por este capítulo.

Antes de rodar comandos, verifique `aws --version`, `aws configure list` e `aws sts get-caller-identity`. Evite `--no-verify-ssl`; não desative verificação TLS para contornar erros de certificado.

## 11. Configuração

Crie o autorizador com a seleção explícita do User Pool e cabeçalho `Authorization`:

```bash
aws apigateway create-authorizer \
  --rest-api-id "$REST_API_ID" \
  --name "RecordsCognitoAuthorizer" \
  --type "COGNITO_USER_POOLS" \
  --provider-arns "$USER_POOL_ARN" \
  --identity-source "method.request.header.Authorization" \
  --authorizer-result-ttl-in-seconds 300 \
  --region "$AWS_REGION"
```

`--rest-api-id` identifica a REST API; `--name` é o nome operacional; `--type` seleciona Cognito User Pools; `--provider-arns` informa o pool; `--identity-source` define o cabeçalho de entrada; `--authorizer-result-ttl-in-seconds` define cache do resultado do autorizador (300 segundos neste exemplo). TTL `0` desabilita cache. A resposta contém o `id` do autorizador: salve-o como `<AUTHORIZER_ID>`. O cache não é duração do token Cognito e não deve ser confundido com expiração do JWT.

Se o pool estiver em outra região, construa o ARN com a região dele e confirme suporte/configuração entre regiões conforme a documentação aplicável. Para este exemplo, use a mesma região `us-east-1`. Não informe `--authorizer-uri`: ele é usado por autorizadores Lambda TOKEN/REQUEST, não para este Cognito authorizer.

Valide a criação:

```bash
aws apigateway get-authorizers --rest-api-id "$REST_API_ID" --region "$AWS_REGION"
```

Resultado esperado: `RecordsCognitoAuthorizer`, tipo `COGNITO_USER_POOLS`, ARN do User Pool e source `method.request.header.Authorization`. Se o comando retornar `BadRequestException`, verifique se o ARN do pool tem formato `arn:aws:cognito-idp:<região>:<conta>:userpool/<id>`, se o pool existe e se a API ID está correta. O comando `create-authorizer` falhará se tentar criar nome/configuração inválida; não crie duplicatas sem antes listar autorizadores existentes.

## 12. Parametrização

Escolha estratégia do token por método. Para laboratório sem OAuth customizado, deixe **Authorization Scopes** vazio e envie ID token. Para scopes OAuth, configure primeiro resource server/scopes e app client no Cognito. No método API Gateway, os nomes devem corresponder exatamente aos scopes configurados; então envie access token emitido para aquele app client com os scopes necessários.

Uma expressão de validação do token que confira `aud` pode ser usada com ID token. A documentação alerta que o access token não contém claim `aud`; portanto, uma validação configurada para `aud` rejeita o access token. Em métodos com scopes, não aplique uma expressão incompatível com o formato do access token. [2]

TTL de cache maior pode reduzir trabalho repetido, mas decisões de autorização em cache podem atrasar a observação de mudanças de acesso. Comece com TTL curto no laboratório; para produção, decida o valor após avaliar risco, volume e requisitos de revogação/atualização. O cache não transforma autorizador em mecanismo de autorização por item.

## 13. Exemplos

**Laboratório, autenticação simples:** configure `GET /records` e `POST /records` com autorizador e scopes vazios. O cliente manda um ID token válido. Faça também a autorização de ownership na Lambda.

**Produção, scopes OAuth:** configure `GET /records` e `GET /records/{id}` com `records-api/records.read`; configure operações de escrita com `records-api/records.write`. Envie access token. O prefixo `records-api` é apenas ilustrativo: use o identificador real do resource server e os scopes criados no seu pool.

**Método público:** selecione `NONE`/sem autorizador somente se a operação for deliberadamente pública. Verifique se não há métodos alternativos ou métodos de escrita deixados sem proteção por acidente. Se o método aceitar conteúdo, ainda valide schema, tamanho, rate limits e abuso.

## 14. CLI completo quando pertinente

O CLI pode criar o autorizador e alterar métodos existentes. Obtenha recursos e IDs primeiro:

```bash
aws apigateway get-resources \
  --rest-api-id "$REST_API_ID" --region "$AWS_REGION" \
  --query 'items[].{path:path,id:id,methods:resourceMethods}'

aws apigateway get-authorizers \
  --rest-api-id "$REST_API_ID" --region "$AWS_REGION" \
  --query 'items[].{name:name,id:id,type:type,source:identitySource}'
```

Defina os IDs copiados do resultado, não use os valores de exemplo literalmente:

```bash
export AUTHORIZER_ID="<AUTHORIZER_ID>"
export RECORDS_RESOURCE_ID="<RESOURCE_ID_FOR_RECORDS>"
export RECORD_ID_RESOURCE_ID="<RESOURCE_ID_FOR_RECORDS_ID>"
```

Atualize cada método privado para associar o autorizador. Exemplo de leitura de coleção com ID token (scopes vazios):

```bash
aws apigateway update-method \
  --rest-api-id "$REST_API_ID" \
  --resource-id "$RECORDS_RESOURCE_ID" \
  --http-method GET \
  --patch-operations \
    "op=replace,path=/authorizationType,value=COGNITO_USER_POOLS" \
    "op=replace,path=/authorizerId,value=${AUTHORIZER_ID}" \
  --region "$AWS_REGION"
```

Para um método com OAuth scope (exemplo `GET /records/{id}`), associe o autorizador e configure a lista de scopes. A operação `add` insere a lista se a propriedade estiver ausente; se já existir, use `replace`.

```bash
aws apigateway update-method \
  --rest-api-id "$REST_API_ID" \
  --resource-id "$RECORD_ID_RESOURCE_ID" \
  --http-method GET \
  --patch-operations \
    "op=replace,path=/authorizationType,value=COGNITO_USER_POOLS" \
    "op=replace,path=/authorizerId,value=${AUTHORIZER_ID}" \
    "op=add,path=/authorizationScopes/0,value=records-api/records.read" \
  --region "$AWS_REGION"
```

Repita `update-method` para cada verbo/método privado, conforme a matriz aprovada. Se o método tiver scopes existentes, inspecione com `get-method` e use `op=replace` em `/authorizationScopes` com a sintaxe JSON Patch aceita pelo CLI/serviço; evite deixar scopes antigos inadvertidamente. Para remover scopes, remova a propriedade/lista com JSON Patch apropriado e confira o método depois. O modo mais fácil de evitar erro de patch é modificar pela tela Method Request e validar via CLI.

Verifique método e scopes:

```bash
aws apigateway get-method \
  --rest-api-id "$REST_API_ID" \
  --resource-id "$RECORD_ID_RESOURCE_ID" \
  --http-method GET --region "$AWS_REGION"
```

O JSON deve mostrar `authorizationType: COGNITO_USER_POOLS`, `authorizerId` esperado e, se aplicável, `authorizationScopes`. Erro `NotFoundException` aponta normalmente para API/resource/método incorreto. `BadRequestException` em patch pode indicar operação `add`/`replace` inadequada ou nome de scope malformado; leia o método antes e corrija a operação.

Implante as alterações em um stage:

```bash
aws apigateway create-deployment \
  --rest-api-id "$REST_API_ID" \
  --stage-name "$STAGE" \
  --description "Ativa Cognito authorizer em Records" \
  --region "$AWS_REGION"
```

`create-deployment` publica a configuração atual e cria/atualiza o stage indicado. Resultado esperado: deployment ID e stage atualizado. Sem implantação, chamadas ao stage podem continuar usando configuração anterior. Permissões insuficientes geram `AccessDenied`; stage/API inválidos exigem corrigir placeholders. A URL invocável tem formato `https://<REST_API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>/records` (placeholder, não endpoint real).

## 15. Código comentado quando pertinente

Não se escreve código de autorizador Lambda: o Cognito User Pools authorizer é um recurso gerenciado do API Gateway. Ainda assim, a Lambda de negócio deve obter o proprietário das claims validadas. Exemplo didático para integração proxy REST:

```python
from decimal import Decimal
import json


def json_default(value):
    # boto3/DynamoDB pode devolver Decimal; JSON padrão não o serializa.
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def handler(event, context):
    authorizer = event.get("requestContext", {}).get("authorizer", {})
    claims = authorizer.get("claims", {})
    user_id = claims.get("sub")
    if not user_id:
        # Defesa adicional; não aceitar userId do request como substituto.
        return response(401, {"message": "Identidade ausente"})

    # Nunca use body/query/path userId para determinar o proprietário.
    # Em leitura/escrita, limite as chaves DynamoDB a userId + itemId.
    return response(200, {"userId": user_id})


def response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=json_default),
    }
```

Adapte a lógica ao roteamento já existente em `RecordsApiFunction`; esse fragmento não implementa CRUD. Para `/records/{id}`, busque por `userId = claims.sub` e `itemId = id`. Para listagem, faça query particionada pelo mesmo `userId`. Se item não pertencer ao usuário, decida política de resposta sem expor dados; `403` é apropriado para acesso autenticado negado. Nunca confie em `userId` fornecido pelo cliente. A conversão de `Decimal` é necessária ao serializar resultados DynamoDB para JSON; escolha política de precisão adequada ao domínio em produção.

## 16. Console

No console AWS, selecione a REST API correta e abra **Authorizers**. Crie um autorizador com nome claro, tipo Cognito, escolha a região e o User Pool correto e informe `Authorization` em **Token source**. Selecione **Create authorizer**. Em seguida, navegue em **Resources**, abra o método (por exemplo `GET /records`), edite **Method request**, selecione o autorizador e configure **Authorization Scopes** conforme o modelo do método. Escopos vazios significam ID token; scopes OAuth significam access token. Salve.

Repita por método, sem presumir que proteger um método protege os demais métodos do mesmo caminho. Para um método intencionalmente público, mantenha autorização apropriada explicitamente. Por fim, escolha **Deploy API**, selecione ou crie stage e implante. A documentação AWS ressalta que alterações precisam ser implantadas para propagarem. [2]

Use **Test authorizer** apenas como verificação auxiliar de ID token: a documentação diz que não é possível usar access token nessa função de teste. Teste os métodos efetivamente implantados com o token correto. [2]

## 17. Integrações

Em integração Lambda proxy, o Gateway entrega contexto da requisição e claims em `event.requestContext.authorizer.claims`. O formato não é o do JWT authorizer de HTTP API, cujo evento usa estrutura própria. Não leia claims decodificando token manualmente na Lambda como substituto da validação do Gateway.

A role de execução `RecordsApiFunction` deve ter permissões mínimas para a tabela `Records` e, se aplicável, `status-index`. O autorizador Cognito não concede permissões DynamoDB à Lambda nem altera IAM da função. API Gateway precisa da permissão de invocação da Lambda, configurada no recurso da função quando a integração é criada.

Se houver mapeamento de integração não-proxy, configure explicitamente a passagem de claims no template de mapeamento e revise cuidadosamente a sintaxe; este capítulo assume proxy REST. O mapeamento não deve permitir que dado não confiável do corpo substitua a identidade.

## 18. Segurança

Use HTTPS para todas as chamadas e não registre tokens completos. Tokens são credenciais bearer: quem os obtém pode usá-los enquanto válidos e aceitos. Não exponha client secret em aplicativo público, script Postman compartilhado ou ambiente de navegador. Restrinja scopes concedidos ao app client e configure somente scopes necessários em cada método.

A validade do token não implica propriedade do registro. Derive `userId` exclusivamente de `claims.sub`; aplique filtros por proprietário em todas as leituras, atualizações e exclusões. Se uma ação administrativa depender de grupo, verifique `cognito:groups` em lógica explícita, considerando que claim/grupo deve vir do token aceito e que mudanças podem não refletir em tokens já emitidos até nova emissão/expiração.

Em produção, use logs estruturados sem credenciais, métricas e alarmes para erros/autorização, throttling e revisão periódica de permissões. Evite informar ao cliente detalhes que revelem existência de registros de outros usuários. A configuração de cache do autorizador e TTL do token são controles diferentes.

## 19. Testes

No Postman, crie uma requisição para `https://<REST_API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>/records`. Para caminho individual use `/records/<ITEM_ID>`. Substitua placeholders pelo endpoint do seu stage e IDs de item de teste.

Em **Authorization**, use **Bearer Token** e cole o token recebido do Cognito sem aspas. Alternativamente, em **Headers**, crie `Authorization: Bearer <TOKEN>`. Não envie prefixo duas vezes. Se o método não tem scopes, escolha ID token. Se tem scope OAuth, escolha access token emitido com o scope correspondente. Configure o corpo JSON para operações de escrita e não inclua `userId` como fonte confiável.

Execute cenários: token correto no método sem scopes; access token com scope correto no método protegido por scopes; token ausente; token expirado; token de outro User Pool; tipo de token incorreto; scope ausente; usuário tentando acessar item de outro `sub`; chamada ao método público planejado. Confira status, corpo, logs da Lambda e se a Lambda foi invocada. Falhas de autenticação barradas no Gateway não devem chegar à função; falhas de ownership ocorrem na Lambda após autenticação.

## 20. Validação

Valide em três camadas. Primeiro, `get-authorizers` confirma tipo, pool e origem `Authorization`. Segundo, `get-method` confirma `authorizationType`, `authorizerId` e scopes de cada verbo. Terceiro, a chamada ao stage implantado confirma o comportamento real.

Use `aws apigateway get-stages --rest-api-id "$REST_API_ID" --region "$AWS_REGION"` para conferir stage/deployment atual. Teste tokens somente em ferramentas seguras; decodificar payload JWT para inspeção não valida assinatura e nunca deve ser tratado como verificação de segurança. Confirme issuer (`iss`), expiração (`exp`) e tipo de token (`token_use`) com cuidado, sem publicar o token.

Critério de aceite: método privado recusa ausência/invalidez de token, aceita o tipo correto, scopes configurados restringem acesso, claims chegam no evento Lambda proxy e acesso a item alheio é negado pela regra da função. Método público, se houver, permanece público apenas por decisão explícita.

## 21. Troubleshooting

- **401 com token válido:** confirme User Pool e região correspondentes ao `iss`, validade/expiração, ausência de espaços ou aspas no header, `Authorization` como source e autorizador associado ao método. Verifique se implantou novamente. Confirme tipo: scopes vazios requerem ID token; scopes definidos requerem access token. [2] [5]
- **401 em método com scopes:** confirme que access token contém scope completo esperado e que o app client pode emitir esse scope. Um ID token não substitui access token nesse método. No Cognito REST, a documentação especifica resposta `401` quando nenhum scope exigido coincide. [2]
- **Access token recusado apesar de scope presente:** confira se há token validation expression baseada em `aud`; access token não possui `aud`, portanto essa validação pode rejeitá-lo. Remova/ajuste a validação incompatível e reimplante. [2]
- **Test authorizer falha para access token:** a ferramenta de teste do console não suporta testar access token; teste a chamada ao stage. [2]
- **401 em todos os métodos:** confira se o cliente manda exatamente `Authorization: Bearer <TOKEN>`, pool certo, recurso/método certo, API implantada e stage/URL corretos. Veja se token veio do app client/pool esperado. [5]
- **403 após autenticação:** verifique autorização da Lambda, ownership (`claims.sub` versus `userId` do item), regras de grupo e eventual resource policy. Um `403` de negócio não se corrige trocando token se a identidade já foi aceita.
- **Alteração não surte efeito:** reimplante a REST API ao stage e confirme que Postman chama o stage correto. Mudanças em método não chegam automaticamente ao deployment ativo. [2]
- **Lambda sem claims:** confirme integração Lambda proxy REST e examine o evento de teste com dados sensíveis removidos; o caminho esperado é `requestContext.authorizer.claims`. Não use estrutura `authorizer.jwt.claims`, própria de outro formato de evento.
- **DynamoDB retorna erro ao serializar JSON:** converta `Decimal` com política explícita antes de `json.dumps`; não descarte precisão de valores decimais financeiros sem decisão de domínio.
- **CLI `AccessDenied`:** a identidade precisa de ações API Gateway/Cognito correspondentes e acesso à conta/região certas. Não conceda permissões amplas como correção permanente; peça a política mínima necessária.

## 22. Boas práticas

Mantenha matriz de métodos, tipo de token, scopes e finalidade documentada e revisada em mudanças. Prefira scopes distintos para leitura e escrita quando o fluxo OAuth do produto exigir autorização por operação. Associe autorizador método a método e use testes automatizados para cada verbo e rota.

Centralize a extração de `sub` na camada de entrada da Lambda, valide sua presença e proíba `userId` em payload de escrita ou ignore-o. Use as chaves `userId` + `itemId` para restringir as operações DynamoDB. Trate grupos como atributo de política, não como prova de ownership.

Use TTL de cache conscientemente, sem armazenar tokens ou claims sensíveis em logs. Separe ambiente de laboratório e produção: em laboratório use dados descartáveis e client app de teste; em produção controle fluxo OAuth, callbacks, scopes, segredo de clientes confidenciais, logs e resposta a incidentes. Reavalie runtimes Python Lambda suportados antes de deploy e faça atualização planejada, sem fixar promessa de suporte por este capítulo.

## 23. Operação

Mudanças no User Pool, app client, scopes, autorizador, métodos ou integração devem ter dono, revisão e implantação controlada. Após cada alteração de método, publique deployment no stage correspondente e faça smoke test com tokens adequados. Para rollback, reimplante a configuração previamente aprovada ou restaure a definição versionada da API; não conte que editar console reverta automaticamente o stage.

Monitore respostas 4xx/5xx, latência, throttling e erros da Lambda. Diferencie rejeição pelo Gateway de negativa de ownership na aplicação. Procedimentos de suporte nunca devem solicitar que usuários compartilhem tokens bearer. Faça rotação/revogação conforme as capacidades e o fluxo Cognito adotados, verificando efeitos de tokens já emitidos e cache.

## 24. Checklist

- [x] API selecionada é **REST API**, não HTTP API.
- [x] User Pool ID/região conferem com issuer do token.
- [x] Tipo do autorizador é `COGNITO_USER_POOLS`.
- [x] Token source é `Authorization`.
- [x] Cada método privado tem o autorizador correto; públicos são intencionais.
- [x] Métodos sem scopes recebem ID token.
- [x] Métodos com scopes recebem access token e scopes corretos.
- [x] Validação `aud` não bloqueia access tokens.
- [x] API foi implantada no stage que Postman chama.
- [x] Lambda extrai `sub` de `event.requestContext.authorizer.claims`.
- [x] Nenhuma operação confia em `userId` do request.
- [x] Ownership é testado na Lambda e DynamoDB usa chaves corretas.
- [x] Respostas DynamoDB `Decimal` são serializadas explicitamente.
- [x] Tokens, IDs/URLs e credenciais não foram publicados em logs/documentação.
- [x] Runtime Lambda foi verificado na documentação atual antes do deploy.

## 25. Referências oficiais

1. AWS, [Control access to REST APIs using Amazon Cognito user pools as an authorizer]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html).
<br>

2. AWS, [Integrate a REST API with an Amazon Cognito user pool]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-enable-cognito-user-pool.html).
<br>

3. AWS, [Input format of a Lambda proxy integration]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html).
<br>

4. AWS, [Control access to HTTP APIs with JWT authorizers]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html)
<br>e [Choose between REST APIs and HTTP APIs]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-vs-rest.html).
<br>

5. AWS re:Post, [Troubleshoot 401 Unauthorized for API Gateway REST API and Cognito]
<br>(https://repost.aws/knowledge-center/api-gateway-cognito-401-unauthorized).
<br>

6. AWS CLI, [create-authorizer]
<br>(https://docs.aws.amazon.com/cli/latest/reference/apigateway/create-authorizer.html), 
<br>[update-method]
<br>(https://docs.aws.amazon.com/cli/latest/reference/apigateway/update-method.html) 
<br>e [create-deployment]
<br>(https://docs.aws.amazon.com/cli/latest/reference/apigateway/create-deployment.html).
<br>

7. Postman, [Authorization]
<br>(https://learning.postman.com/docs/sending-requests/authorization/authorization/).
<br>

8. AWS, [Using tokens with user pools]
<br>(https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-id-token.html) 
<br>e [OAuth 2.0 grants]
<br>(https://docs.aws.amazon.com/cognito/latest/developerguide/federation-endpoints-oauth-grants.html).
<br>

## 26. Conclusão

O autorizador Cognito `COGNITO_USER_POOLS` é o mecanismo tradicional para proteger métodos de uma API Gateway REST API com tokens do User Pool. A regra operacional principal é inequívoca: sem scopes configurados, use ID token; com scopes OAuth, use access token. Associe o autorizador a cada método, implante ao stage e faça a autorização de negócio na `RecordsApiFunction`, derivando sempre o proprietário de `claims.sub`, nunca de `userId` informado pelo cliente.

------------------------------------------------------------------------

**`Informática para Internet`**

O suporte fornecido por corporações permite-nos o desenvolvimento e implementação de programas, projetos e recursos para Eduardo.Inf.Br. Através dessas parcerias é possível que empreendedores e proprietários de pequenas empresas, recebam ampla variedade de conteúdos e ferramentas por meio de sistemas e suporte. "[Eduardo.Inf.Br](https://informatizar.netlify.app/)".

---

<img 
    align="left" 
    alt="HTML"
    title="HTML" 
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/html5/html5-original.svg" 
/>
<img 
    align="left" 
    alt="CSS" 
    title="CSS"
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/css3/css3-original.svg" 
/>
<img 
    align="left" 
    alt="JavaScript" 
    title="JavaScript"
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/javascript/javascript-original.svg" 
/>
<img 
    align="left" 
    alt="Bootstrap"
    title="Bootstrap" 
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/bootstrap/bootstrap-original.svg" 
/>
<img 
    align="left" 
    alt="Git" 
    title="Git"
    width="30px" 
    style="padding-right: 10px;" 
    src="https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/git/git-original.svg" 
/>
