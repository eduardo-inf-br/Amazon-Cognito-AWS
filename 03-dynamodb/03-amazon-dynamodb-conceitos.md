# 03 — Amazon DynamoDB: conceitos e arquitetura

## 1. Título

**Amazon DynamoDB: conceitos e arquitetura** — capítulo independente para projetar e operar a persistência da API REST Serverless `records`.

Convenções deste capítulo: região placeholder `us-east-1`; tabela `Records`; partition key string `userId`; sort key string `itemId`; GSI opcional `status-index`; rotas `/records` e `/records/{id}`; função Lambda `RecordsApiFunction`; Amazon Cognito User Pool; API Gateway **REST API** com autorizador tradicional **Cognito User Pools**. Todos os identificadores de conta, pool, token, URL, item e usuário exibidos são placeholders conspícuos, nunca credenciais utilizáveis.

## 2. Objetivos

Ao concluir, você poderá explicar como tabelas, itens e atributos são organizados no DynamoDB; modelar leituras por chave em vez de depender de varreduras; criar a tabela Records e consultar itens do usuário; avaliar GSI/LSI, capacidade sob demanda/provisionada, consistência e transações; configurar TTL, backup e criptografia; e conectar esses conceitos à Lambda e aos testes em Postman sem confiar em identidade fornecida pelo cliente.

## 3. Pré-requisitos

Tenha uma conta AWS autorizada a criar e inspecionar recursos DynamoDB, AWS CLI v2 configurada com credenciais de laboratório apropriadas e um terminal com `bash`. Confirme conta e região antes de executar comandos. A role de execução `RecordsApiFunction` deverá receber somente permissões DynamoDB necessárias à tabela e aos índices. O capítulo não cria Cognito, REST API, Lambda nem suas integrações: pressupõe que os recursos estejam sendo montados nos capítulos correspondentes.

A API usa Cognito User Pool e autorizador Cognito configurado em métodos de uma **REST API**. Sem authorization scopes no método, o autorizador REST trata o token como ID token; com scopes OAuth configurados, trata-o como access token e compara os scopes. Isso não é o JWT authorizer de API Gateway HTTP API. Para integração proxy REST, claims validadas estão em `event.requestContext.authorizer.claims`. A Lambda deve extrair `sub` dali e usar exclusivamente esse valor como `userId`; nunca aceitar `userId` do path, query, header ou corpo como identidade ou filtro de autorização. A Lambda ainda aplica ownership ao acesso ao registro. [7]

## 4. Introdução

DynamoDB é um banco NoSQL gerenciado de chave-valor e documentos. Sua modelagem deve começar pelas perguntas que a aplicação precisa responder e pelas chaves que permitem responder sem ler itens irrelevantes. Para a API Records, a consulta central é “listar os registros pertencentes ao usuário autenticado” e a leitura pontual é “obter o registro cujo `itemId` pertence a esse usuário”. O par `(userId, itemId)` atende às duas operações sem busca global.

Uma tabela não exige que todos os itens compartilhem o mesmo conjunto de atributos não-chave. Ainda assim, cada item precisa conter as chaves primárias declaradas. Essa flexibilidade não elimina a necessidade de padronizar os tipos e validar dados na aplicação. [1]

## 5. Conceitos

**Tabela, item e atributo.** Uma tabela é uma coleção de itens; um item é um conjunto de atributos; atributos podem ser escalares ou estruturas documentais. Em `Records`, um item pode ter `userId`, `itemId`, `status`, `title`, `createdAt` e `updatedAt`. A chave primária define identidade do item, enquanto atributos como título podem variar conforme o modelo da aplicação. [1]

**Chave primária composta.** `userId` é a partition key e `itemId` é a sort key. Dois itens podem compartilhar `userId`, mas a combinação deve ser única. O DynamoDB agrupa logicamente itens com a mesma partition key e ordena-os pela sort key. `Query` por `userId` permite recuperar os registros do usuário e, quando necessário, restringir por `itemId`. A leitura pontual exige ambos os valores. Chaves são escalares de tipo string, number ou binary; neste manual ambas são strings. [1]

**Modelo de acesso.** As operações previstas são: criar item com chave composta; listar itens por `userId`; consultar item por `(userId, itemId)`; atualizar ou remover o mesmo item com condição de ownership; e, se o produto exigir, consultar registros por status global usando índice. Uma consulta global por `status` não é satisfeita eficientemente pela chave primária atual; `Scan` não deve substituir um desenho de consulta apropriado.

**GSI e LSI.** Um Global Secondary Index (GSI) tem chave própria, diferente da tabela, e permite consultas através de outras partition keys. O GSI opcional `status-index` pode usar `status` como partition key e `itemId` como sort key, caso a aplicação realmente precise consultar registros por status. Para permitir isolamento ou filtro eficiente por usuário, uma alternativa de modelagem é um GSI com partition key composta lógica, por exemplo atributo `statusUserKey` com valor derivado de status e usuário; isso muda o esquema e deve ser decidido a partir das consultas reais. Não exponha uma consulta global por status a usuários se ela não for autorizada pela regra de negócio. GSIs são eventualmente consistentes e só incluem itens que tenham os atributos de chave do índice. A projeção define atributos disponíveis na consulta ao índice; a chave base é projetada automaticamente. [2] [3]

Um Local Secondary Index (LSI) compartilha a partition key da tabela e usa uma sort key alternativa. Deve ser criado junto com a tabela, e não é necessário para o desenho mínimo atual: sort key `itemId` já atende aos acessos especificados. Evite adicionar LSI ou GSI sem uma consulta que os justifique. [3]

**Capacidade.** No modo sob demanda (`PAY_PER_REQUEST`), a cobrança acompanha solicitações e não é preciso provisionar RCUs/WCUs; é uma opção simples para laboratório e tráfego variável, sem dispensar monitoramento de custo e quotas. No modo provisionado, define-se capacidade de leitura e gravação e pode-se configurar auto scaling; capacidade insuficiente pode causar throttling. Escolha com base em perfil de tráfego medido, tamanho dos itens, consistência e custo, não em palpites. [4]

**Consistência.** Leituras eventualmente consistentes são o padrão para leituras da tabela e são suportadas por GSIs. Leituras fortemente consistentes podem ser solicitadas em operações elegíveis na tabela e LSI; não são suportadas em GSI. Uma leitura forte não transforma o GSI em fonte fortemente consistente. Escolha o nível necessário ao comportamento do endpoint e documente a possível defasagem de leitura. [5]

**Transações.** Transações permitem agrupar operações de leitura/escrita com propriedades ACID nos itens envolvidos, quando uma regra exige que várias alterações tenham sucesso ou falhem juntas. Têm custos e limites próprios, portanto use-as para invariantes reais, não como padrão em cada chamada. Uma operação CRUD em um único item pode normalmente usar `PutItem`, `UpdateItem` ou `DeleteItem` com expressões condicionais. [6]

**TTL.** Time to Live remove itens expirados de forma assíncrona. O atributo configurado deve conter timestamp Unix epoch em segundos como Number. Um item vencido pode continuar existindo por algum tempo; TTL não é temporizador de exclusão imediata nem controle de autorização. Filtre itens expirados nas leituras quando isso for requisito. [8]

**Backup e criptografia.** Configure backups contínuos ou sob demanda de acordo com objetivos de recuperação e política de retenção; planeje e teste restauração. DynamoDB criptografa dados em repouso; configure a chave de criptografia conforme requisitos de governança e acesso. Criptografia em repouso não substitui TLS em trânsito, controle IAM, classificação, retenção ou backup. Consulte as opções e cobranças atuais nos links oficiais antes de definir política de produção. [9] [10]

## 6. Arquitetura

```mermaid
flowchart LR
  C[Cliente / Postman] -->|Bearer token Cognito| G[API Gateway REST API]
  G -->|Cognito User Pools authorizer| L[Lambda RecordsApiFunction]
  L -->|sub validado em claims| A[Autorização de ownership]
  A -->|Query/Get/Put/Update/Delete com userId + itemId| D[(DynamoDB Records)]
  D -. opcional .-> I[(GSI status-index)]
```

O autorizador valida o token no limite da REST API. A função executa autorização de negócio e constrói a chave a partir da claim autenticada. O cliente fornece apenas o identificador `id` da rota ou os atributos permitidos para o registro, nunca o `userId` autoritativo. Um GSI não é mecanismo de autorização: a Lambda ainda deve assegurar que o item retornado pertence ao usuário.

## 7. Componentes

A persistência deste capítulo consiste na tabela `Records` com chave composta string `userId`/`itemId`, modo de capacidade selecionado conscientemente, criptografia em repouso, política de backup, logs e métricas operacionais. O GSI `status-index` é opcional e exige definir projeção, consultas e controle de acesso. A Lambda `RecordsApiFunction` usa SDK boto3 e role IAM restrita. API Gateway REST usa Cognito User Pools authorizer; Postman guarda endpoint e token em ambiente de teste com valores locais seguros. [7] [11]

## 8. Requisitos

Para laboratório: AWS CLI v2, região de trabalho `us-east-1` (placeholder), permissão para DynamoDB create/describe/delete e um nome de tabela ainda não utilizado na conta. Para produção: aprovação de modelo de dados e retenção; orçamento e alertas; plano de recuperação testado; IAM least privilege; política de chave KMS quando aplicável; alarmes de throttling/erros/latência; estratégia de migração sem perda de dados; e revisão de acesso por usuário.

O tamanho máximo de item, quotas de tabela/índices, limites de transação e preços dependem das regras vigentes da AWS. Confira as páginas de quotas e preços oficiais antes de especificar capacidade ou limites de payload; não trate valores observados em laboratório como garantia universal. [12]

## 9. Preparação

Defina placeholders no shell. Substitua `123456789012` por uma conta de teste autorizada; não copie placeholder como se fosse válido.

```bash
export AWS_REGION="us-east-1"
export TABLE_NAME="Records"
export AWS_ACCOUNT_ID="<AWS_ACCOUNT_ID_DE_12_DIGITOS>"
aws sts get-caller-identity --output json
aws configure get region
```

O primeiro comando confirma identidade da sessão; o segundo pode não imprimir região se ela não estiver configurada. Os comandos seguintes explicitam `--region`, portanto não dependem da configuração local. Pare se a conta ou o perfil não forem os esperados. Não cole tokens, senhas ou credenciais em scripts, histórico ou arquivos compartilhados.

## 10. Instalação

Não há instalação de servidor DynamoDB para usar o serviço gerenciado. Instale AWS CLI v2 conforme o guia oficial da plataforma, configure um perfil com credenciais temporárias/SSO apropriadas e, para desenvolvimento Python, instale boto3 no ambiente isolado do projeto (`python -m pip install boto3`). O runtime de exemplo pode ser Python 3.12 **somente se** estiver atualmente disponível e suportado na região/serviço alvo; verifique a lista de runtimes Lambda suportados no momento da implantação. O código deste capítulo usa APIs boto3, não depende de uma versão de runtime afirmada como suporte permanente. [13]

## 11. Configuração

Crie a tabela mínima em modo sob demanda. `attribute-definitions` declara somente os atributos que participam das chaves; atributos comuns como `status` não precisam ser declarados ao criar tabela sem índice. `key-schema` indica partition e sort keys. `PAY_PER_REQUEST` evita definir capacidade provisionada inicial.

```bash
aws dynamodb create-table \
  --table-name "$TABLE_NAME" \
  --attribute-definitions \
    AttributeName=userId,AttributeType=S \
    AttributeName=itemId,AttributeType=S \
  --key-schema \
    AttributeName=userId,KeyType=HASH \
    AttributeName=itemId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST \
  --region "$AWS_REGION" \
  --output json
```

Pré-requisitos: credenciais válidas e nome livre na região. `HASH` significa partition key; `RANGE`, sort key; `S`, string. Resultado esperado: resposta com `TableDescription` e estado inicial `CREATING`. Espere ficar ativa e valide:

```bash
aws dynamodb wait table-exists --table-name "$TABLE_NAME" --region "$AWS_REGION"
aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$AWS_REGION" \
  --query 'Table.{Name:TableName,Status:TableStatus,Key:KeySchema,Billing:BillingModeSummary.BillingMode}'
```

Resultado esperado: `Records`, estado `ACTIVE`, chaves `userId` HASH e `itemId` RANGE, modo sob demanda. Se ocorrer `ResourceInUseException`, a tabela já existe: inspecione-a antes de reutilizar; não a apague automaticamente. `AccessDeniedException` indica role/permissão ou política de organização; peça acesso mínimo necessário. `ValidationException` geralmente indica atributo/schema ou nome inválido: confira maiúsculas/minúsculas, tipos e formato dos argumentos. Uma região equivocada pode criar tabela em local inesperado; valide sempre `--region`.

## 12. Parametrização

Na Lambda, injete o nome da tabela pela variável de ambiente `TABLE_NAME=Records` e configure a role de execução com ações apenas necessárias, por exemplo `dynamodb:GetItem`, `Query`, `PutItem`, `UpdateItem` e `DeleteItem` limitadas ao ARN da tabela e, em consulta de índice, ao ARN `...:table/Records/index/status-index`. Não conceda `Scan` se a API não precisa dele. Este capítulo não fornece comando para alterar role existente, pois seu nome e políticas são específicos do projeto.

Escolha PAY_PER_REQUEST para começar em laboratório com volume imprevisível. Em produção, compare telemetria e custo com provisionado; habilite auto scaling e capacity alarms se provisionado. A capacidade da tabela e a de GSI provisionado devem ser planejadas de acordo com suas cargas. Alterar o modo tem restrições operacionais; consulte a documentação antes de uma migração. [4]

Se status-index for adotado, especifique `status` como string e `itemId` como string no schema do índice. O item deve possuir `status` válido para integrar o GSI. Decida também os atributos projetados, por exemplo `INCLUDE` com `title`, `createdAt` e `userId`, ou `ALL` apenas quando justificado. O GSI pode ser criado ao criar a tabela, mas este modelo mínimo deliberadamente não o cria por padrão.

## 13. Exemplos

Exemplo conceitual de item — identificadores são deliberadamente fictícios:

```json
{
  "userId": "<COGNITO_SUB_VALIDADO_DO_USUARIO>",
  "itemId": "<UUID_DO_REGISTRO>",
  "title": "<TITULO_DE_EXEMPLO>",
  "status": "<STATUS_VALIDADO>",
  "createdAt": "<TIMESTAMP_ISO8601_UTC>"
}
```

O endpoint `GET /records` deve consultar `Records` com `KeyConditionExpression` em `userId`, derivado de claim `sub`, e paginação por `LastEvaluatedKey`. `GET /records/{id}` deve chamar `GetItem` com `userId` da claim e `itemId` vindo do path. Se não houver correspondência, responder 404 sem revelar se o identificador existe sob outro usuário. Em `PUT`/`PATCH`/`DELETE`, a chave composta também é sempre formada pelo `sub` e pelo `id`; use condição para impedir sobrescrita indevida quando o fluxo precisar proteger concorrência.

`status-index` serve a consultas de produto que realmente filtram por status. Um índice por `status` puro pode concentrar tráfego em poucas chaves e também expor um conjunto entre usuários. Para lista por usuário, a tabela base é a consulta apropriada; para consulta status dentro de tenant, modele explicitamente uma chave alternativa que inclua usuário ou valide ownership após consulta, considerando a distribuição e cardinalidade. Nunca use `Scan` como substituto casual de `Query`.

## 14. CLI completo quando pertinente

As operações do CLI abaixo servem ao laboratório e inspeção. Não use chave real ou dados pessoais.

Gravar um item de teste:

```bash
aws dynamodb put-item \
  --table-name "$TABLE_NAME" \
  --item '{"userId":{"S":"<SUB_DE_TESTE>"},"itemId":{"S":"<ID_DE_TESTE>"},"title":{"S":"<TITULO_FICTICIO>"},"status":{"S":"<STATUS_FICTICIO>"}}' \
  --condition-expression 'attribute_not_exists(userId) AND attribute_not_exists(itemId)' \
  --region "$AWS_REGION"
```

A condição impede substituir inadvertidamente uma chave existente. Para leitura pontual, forneça as duas chaves:

```bash
aws dynamodb get-item \
  --table-name "$TABLE_NAME" \
  --key '{"userId":{"S":"<SUB_DE_TESTE>"},"itemId":{"S":"<ID_DE_TESTE>"}}' \
  --consistent-read \
  --region "$AWS_REGION" --output json
```

`--consistent-read` solicita leitura forte na tabela. Remova-o se consistência eventual for aceitável; não é válido para consulta de GSI.

Consultar os itens de um usuário com Query:

```bash
aws dynamodb query \
  --table-name "$TABLE_NAME" \
  --key-condition-expression 'userId = :uid' \
  --expression-attribute-values '{":uid":{"S":"<SUB_DE_TESTE>"}}' \
  --region "$AWS_REGION" --output json
```

Em teste manual, `<SUB_DE_TESTE>` representa exclusivamente um usuário fictício provisionado para laboratório. Em API real, não permita que o cliente escolha esse valor.

Excluir o item de teste:

```bash
aws dynamodb delete-item \
  --table-name "$TABLE_NAME" \
  --key '{"userId":{"S":"<SUB_DE_TESTE>"},"itemId":{"S":"<ID_DE_TESTE>"}}' \
  --condition-expression 'attribute_exists(userId)' \
  --region "$AWS_REGION"
```

O CLI usa formato DynamoDB AttributeValue (`S` para string), diferente do JSON comum usado pela API. A condição de remoção evita operação silenciosa se item não existir. Para conferir configuração, use `describe-table`; para métricas e atividade, use CloudWatch conforme a política operacional. Limpar laboratório é uma ação destrutiva: confirme que está na conta, região e tabela corretas antes de remover qualquer tabela.

## 15. Código comentado quando pertinente

Trecho ilustrativo para handler Lambda com boto3 resource. O roteamento HTTP é simplificado; adapte os métodos e respostas à API. O ponto de segurança é essencial: `sub` vem da claim validada pelo autorizador Cognito da REST API, e nunca do corpo ou query. O código serializa `Decimal`, pois boto3 representa números DynamoDB como `Decimal`, tipo que o encoder JSON padrão do Python não aceita.

```python
import json
import os
from decimal import Decimal
from boto3.dynamodb.conditions import Key
import boto3

TABLE_NAME = os.environ["TABLE_NAME"]
ddb = boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "us-east-1"))
table = ddb.Table(TABLE_NAME)


def json_default(value):
    # DynamoDB retorna números como Decimal; serialize inteiros sem perda.
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=json_default),
    }


def lambda_handler(event, context):
    # Em integração proxy REST com Cognito User Pools authorizer.
    claims = (event.get("requestContext", {})
                  .get("authorizer", {})
                  .get("claims", {}))
    user_id = claims.get("sub")
    if not user_id:
        return response(401, {"message": "Não autenticado"})

    method = event.get("httpMethod", "")
    path_params = event.get("pathParameters") or {}

    if method == "GET" and not path_params.get("id"):
        result = table.query(
            KeyConditionExpression=Key("userId").eq(user_id)
        )
        # Produção: retornar/aceitar cursor LastEvaluatedKey para paginação.
        return response(200, {"items": result.get("Items", [])})

    if method == "GET" and path_params.get("id"):
        item_id = path_params["id"]
        result = table.get_item(
            Key={"userId": user_id, "itemId": item_id}
        )
        item = result.get("Item")
        return response(200, item) if item else response(404, {"message": "Não encontrado"})

    return response(405, {"message": "Método não implementado neste exemplo"})
```

Este trecho não implementa validação completa de payload, CORS, criação/atualização, paginação serializada, logs estruturados nem respostas de erro AWS. Em produção, valide tipos e limites, não devolva dados internos, trate exceções com identificador de correlação e evite logar tokens/dados sensíveis. Se usar `Decimal` em campos fracionários, converter para `float` pode introduzir arredondamento; para valores financeiros prefira representação decimal textual ou estratégia explícita de serialização sem perda.

## 16. Console

No Console AWS, selecione `us-east-1` (placeholder), abra DynamoDB e crie a tabela `Records`, partition key `userId` tipo String e sort key `itemId` tipo String. Selecione modo sob demanda para laboratório. Revise criptografia e configuração de backup conforme a conta e política. Depois de criada, aguarde status ativo e confirme esquema, capacidade e índices em detalhes da tabela.

Para adicionar o GSI opcional, abra a seção de índices e defina `status-index` com partition key `status` (String) e sort key `itemId` (String), escolhendo projeção mínima que atenda consultas. O índice pode levar tempo para ficar ativo e itens sem atributo de chave não serão incluídos. Faça a mudança em ambiente de desenvolvimento primeiro e meça impacto. Na produção, use revisão de change, migração e plano de rollback; não clique em apagar tabela para resolver erro de aplicação.

## 17. Integrações

A role de `RecordsApiFunction` autoriza chamadas de dados; o Cognito authorizer não concede permissão DynamoDB. API Gateway autentica a chamada, Lambda toma decisões de ownership, IAM autoriza a função a acessar a tabela. A role deve ser limitada por ARN, ações e recursos, incluindo ARN de índice somente se necessário.

No Postman, crie ambiente separado por ambiente de implantação e use variáveis `base_url`, `id` e `cognito_token`. Use `{{base_url}}/records` e header `Authorization: Bearer {{cognito_token}}`, conforme formato da integração. Armazene token como valor local/secure e nunca exporte ou compartilhe valor real. Postman permite alternar ambientes e usar variáveis; assegure que o endpoint ativo corresponde ao ambiente correto. [11]

Com token sem scopes no método REST, envie ID token; com scopes OAuth configurados, envie access token e garanta scope exigido. O autorizador REST tradicional Cognito User Pools é diferente do JWT authorizer próprio de HTTP API. [7]

## 18. Segurança

**Ownership é regra da aplicação.** Ignore qualquer `userId` enviado pelo cliente. Leia `event.requestContext.authorizer.claims.sub`, valide presença e construa todas as chaves com esse valor. A autenticação de API Gateway não garante que um usuário só acesse seus próprios dados. Para índices globais, verificar propriedade antes de devolver informação é obrigatório; prefira índices cujas chaves também expressem o limite de tenant quando consultas por tenant forem requisito.

Use TLS para chamadas AWS e API; restrinja role Lambda a ações e tabela necessárias; proteja tokens no Postman; limite payload e atributos editáveis; use expressões condicionais quando concorrência ou criação exclusiva importar; monitore CloudTrail/CloudWatch conforme política. Criptografia em repouso padrão e/ou chave gerenciada pelo cliente deve ser escolhida conforme classificação e governança. Não coloque credenciais no item DynamoDB. TTL pode apagar dados mas não substitui política formal de retenção e exclusão. Faça backup e teste restauração.

## 19. Testes

1. Crie tabela de laboratório e confirme chaves e estado `ACTIVE`.
2. Grave dois itens sob `<SUB_DE_TESTE>` com `itemId` distintos; grave outro sob `<OUTRO_SUB_DE_TESTE>`.
3. Execute `Query` com o primeiro `userId`: deve retornar somente itens dessa partition key.
4. Execute `GetItem` com par correto e incorreto: o par incorreto não deve revelar registro de outro usuário.
5. Na REST API, chame `/records` com token inválido/ausente: deve ser negado pelo autorizador. Com token válido do usuário A, tente ID pertencente ao usuário B: Lambda deve devolver resposta indistinguível de não encontrado conforme política da API.
6. Teste payload que contém `userId` diferente do `sub`; confirme que Lambda não usa o valor enviado.
7. Se configurou GSI, teste consulta por chave indexada e lembre que leitura de GSI é eventualmente consistente.
8. Teste resposta contendo número DynamoDB: JSON deve ser serializável sem erro `Object of type Decimal is not JSON serializable`.

Use dados fictícios e tokens próprios de laboratório, nunca tokens expostos em logs, documentação ou coleção exportada.

## 20. Validação

A implantação mínima está validada quando `describe-table` confirma tabela ativa, chave primária correta e modo escolhido; `put-item` seguido de `get-item` funciona; `query` por `userId` não mistura usuários; Lambda obtém `sub` do contexto authorizer e ignora `userId` de request; e respostas numéricas são serializadas corretamente.

Para GSI, confirme estado `ACTIVE`, esquema/projeção esperados e teste consultas com itens que possuam os atributos de chave. Para produção, documente capacidade, retenção, encryption key, backups, alertas e restauração testada. Não declare proteção de recuperação apenas porque um backup foi habilitado: exercite o procedimento de restore em ambiente não produtivo.

## 21. Troubleshooting

- **`ResourceNotFoundException`:** nome ou região incorretos, ou tabela ainda indisponível. Execute `describe-table` com a mesma região e aguarde `table-exists`.
- **`ResourceInUseException`:** nome já existe ou operação de tabela em curso. Inspecione recurso existente; não o substitua destrutivamente.
- **`AccessDeniedException`:** confira principal AWS, role Lambda e política IAM para tabela/índice. Não resolva com `dynamodb:*` amplo em produção.
- **`ValidationException` em Query:** chave não corresponde ao schema ou expressão está malformada. Query da tabela precisa igualdade na partition key; use `KeyConditionExpression`, não filtro como substituto da chave.
- **Throttle/`ProvisionedThroughputExceededException`:** modo provisionado pode estar subdimensionado ou carga concentrada; examine métricas e capacidade, comportamento de retry/backoff e hot keys. Para provisionado, avalie auto scaling; para sob demanda, confira quotas e padrão de chaves.
- **Itens não aparecem no GSI:** verifique se cada item contém atributos de chave com tipos aceitos; aguarde índice ativo e considere propagação eventualmente consistente.
- **403/401 da API:** valide token adequado ao método, fonte `Authorization`, user pool/região, expiração e scopes. Método REST sem scopes espera ID token; método com scopes usa access token. Confirme que mudanças no autorizador foram implantadas/reimplantadas no stage. [7]
- **403 ou dado de outro usuário:** verifique caminho do `sub` em `event.requestContext.authorizer.claims` e confirme que toda chave usa claim autenticada. Não use `userId` do request.
- **Erro JSON Decimal:** use serializador explicitamente compatível com `Decimal`; defina tratamento sem perda para decimais fracionários.
- **TTL não remove imediatamente:** comportamento esperado; TTL é assíncrono e pode levar dias. Filtre vencidos se endpoint não deve retorná-los. [8]
- **Restore/dados ausentes:** consulte estado e ponto de recuperação disponíveis; restauração cria tabela restaurada e requer validação/mudança de configuração, não presuma que altera a tabela original no lugar. Confira guia de backup/restore. [9]

## 22. Boas práticas

Projete a partir de padrões de acesso e prefira `Query`/`GetItem` pela chave. Mantenha nomes e tipos de atributos estáveis. Use UUID ou identificador não previsível para `itemId` quando adequado, mas não considere isso autorização. Evite excesso de índices: cada índice acrescenta armazenamento, propagação de escrita, custo e escolhas operacionais. Projete apenas atributos necessários para o índice e use paginação em consultas.

Implemente condições para concorrência e idempotência conforme a semântica do endpoint. Escolha consistência por requisito. Aplique TTL apenas a dados realmente expiráveis e aceite sua natureza assíncrona. Planeje capacidade e custo com métricas reais. Versione mudanças de modelo e execute migrações incrementais. Faça backup compatível com RPO/RTO e ensaie restauração.

## 23. Operação

Acompanhe consumo/capacidade, throttling, erros, latência, tamanho e crescimento dos itens, falhas Lambda, idade de registros TTL e estado dos backups. Defina alarmes por impacto de negócio e revise tendência de custos. No modo provisionado, mantenha limites e auto scaling coerentes com pico e latência de escala; no modo sob demanda, monitore picos e quotas. Revise periodicamente permissões IAM, retenção, chaves e acesso a backups.

Antes de mudança de chave ou índice, planeje compatibilidade entre versões da Lambda, backfill se necessário, leitura/escrita durante a migração e rollback. A chave primária não é alterada in-place como simples configuração: migração pode exigir nova tabela e cópia validada. Em incidente, preserve evidências, limite acesso e use runbook de recuperação aprovado.

## 24. Checklist

- [x] Tabela `Records` usa `userId` String como HASH e `itemId` String como RANGE.
- [x] Consultas correspondem a padrões de acesso documentados e não dependem de Scan rotineiro.
- [x] GSI `status-index` existe somente se requisito real o justificar; projeção e ownership foram revisados.
- [x] Modo sob demanda/provisionado escolhido com justificativa e monitoramento.
- [x] Consistência eventual/forte definida por operação; limitação de GSI considerada.
- [x] Transação usada apenas para invariantes multi-item necessários.
- [x] TTL configurado como epoch Unix Number e consumidor tolera atraso de exclusão.
- [x] Backup e restauração testados; retenção e RPO/RTO definidos.
- [x] Criptografia em repouso e controle de acesso documentados.
- [x] Lambda extrai `sub` exclusivamente das claims Cognito validadas e faz autorização de ownership.
- [x] Role IAM é least privilege e inclui índice apenas quando necessário.
- [x] Respostas JSON tratam `Decimal` explicitamente.
- [x] Postman separa ambientes e não compartilha token real.
- [x] Região e conta foram confirmadas antes de qualquer operação destrutiva.

## 25. Referências oficiais

[1] "Componentes principais do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.CoreComponents.html
<br>

[2] "Índices globais secundários"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html
<br>

[3] "Índices locais secundários"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/LSI.html
<br>

[4] "Modo de capacidade provisionada"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/ProvisionedThroughput.html
<br>

[5] "Consistência de leitura no DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html
<br>

[6] "Transações no DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transactions.html
<br>

[7] "Integrar REST API com Cognito User Pool"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-enable-cognito-user-pool.html
<br>

[8] "Time to Live no DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html
<br>

[9] "Backup e restauração do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Backup-and-Restore.html
<br>

[10] "Criptografia em repouso no DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/EncryptionAtRest.html
<br>

[11] "Ambientes e variáveis no Postman"
<br>https://learning.postman.com/docs/use/send-requests/variables/managing-environments
<br>

[12] "Quotas de serviço do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/ServiceQuotas.html
<br>

[13] "Runtimes Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

## 26. Conclusão

A tabela Records usa uma chave composta que alinha diretamente os acessos por usuário: `userId` identifica a partition e `itemId` individualiza o registro. Esse desenho mantém as consultas principais simples, mas não substitui a autorização de ownership: a identidade deve vir da claim `sub` validada pelo autorizador Cognito da REST API e a Lambda deve usá-la em todas as chaves. Índices, capacidade, consistência, transações, TTL, backup e criptografia são decisões orientadas por requisitos, métricas e políticas operacionais; introduza cada recurso conscientemente e valide sua configuração antes de produção.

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
