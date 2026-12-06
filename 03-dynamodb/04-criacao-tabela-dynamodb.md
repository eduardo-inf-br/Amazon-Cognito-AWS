# 04 — Criação e configuração da tabela DynamoDB

## 1. Título

Este capítulo implementa a tabela `Records` para a API REST Serverless `records`, com chaves `userId` (partition key) e `itemId` (sort key), capacidade sob demanda, criptografia em repouso, TTL opcional e índice secundário global opcional `status-index`.

## 2. Objetivos

Ao concluir, você terá criado e validado a tabela pelo console ou pela AWS CLI, inserido, consultado e excluído registros, compreendido como a Lambda `RecordsApiFunction` deve restringir os dados ao usuário autenticado e preparado verificações reproduzíveis no Postman. A criação da tabela não implementa as rotas nem substitui a autorização de negócio na Lambda.

## 3. Pré-requisitos

É necessário ter uma conta AWS autorizada a administrar DynamoDB, AWS CLI v2 instalado e configurado por um perfil IAM apropriado, acesso ao console AWS e Postman instalado. Use uma conta de laboratório separada para experimentar. Para CLI, confirme a identidade e a região antes de executar comandos:

```bash
aws --version
aws sts get-caller-identity --query '{Account:Account,Arn:Arn}' --output table
aws configure get region
```

O valor de região deste capítulo é o placeholder `us-east-1`; altere-o somente se todas as partes da aplicação forem implantadas na mesma região. Não coloque chaves de acesso, tokens, senhas ou outros segredos nos comandos compartilhados, no repositório ou em capturas de tela.

## 4. Introdução

DynamoDB é um banco de dados NoSQL gerenciado. A tabela guarda os registros da API e sua chave primária composta permite que registros do mesmo usuário sejam agrupados pela partition key `userId` e distinguidos pela sort key `itemId`. O desenho favorece a consulta dos registros de um usuário sem fazer uma varredura integral da tabela. [1] [2]

O DynamoDB cifra dados em repouso por padrão. A opção abaixo explicita a criptografia gerenciada pelo serviço com chave AWS-owned. TTL, caso habilitado, é apenas uma política de expiração assíncrona: não promete excluir um item exatamente no instante definido. [3] [4]

## 5. Conceitos

- **Partition key (`userId`)**: identifica o agrupamento usado para distribuir e consultar itens.
- **Sort key (`itemId`)**: diferencia itens sob a mesma partition key. A combinação `userId` + `itemId` identifica unicamente cada item.
- **Atributos**: atributos que não são chaves, como `status`, `title`, `createdAt` e `expiresAt`, são gravados junto ao item. DynamoDB não exige declarar antecipadamente esses atributos comuns.
- **GSI (`status-index`)**: índice secundário global opcional para consultas por `status`. O índice proposto usa partition key `status` e sort key `userId`; consulte o estado por status e depois aplique a regra de ownership na aplicação. Um GSI não é uma barreira de autorização e leituras em GSI são eventualmente consistentes. Projete-o somente se houver uma consulta real que o justifique. [5]
- **On-demand**: modo `PAY_PER_REQUEST`, que cobra por solicitações de leitura e escrita conforme uso, sem configurar capacidade provisionada. Não significa custo zero ou ausência de limites. [6]
- **TTL**: atributo numérico Unix epoch em segundos, aqui chamado `expiresAt`. Itens vencidos podem continuar aparecendo por algum tempo; a aplicação não deve tratar TTL como mecanismo de segurança ou limpeza imediata. [4]
- **Criptografia em repouso**: a opção `AES256` nesta criação usa chave gerenciada pela AWS. Acesso à tabela continua controlado por IAM; criptografia não substitui controle de acesso. [3]

## 6. Arquitetura

```mermaid
flowchart LR
  U[Cliente Postman] -->|Bearer token Cognito| APIG[API Gateway REST API]
  APIG -->|Cognito User Pools authorizer| L[Lambda RecordsApiFunction]
  L -->|DynamoDB API por IAM role| D[(DynamoDB Records)]
  D -. opcional .-> G[status-index]
```

API Gateway REST com autorizador `COGNITO_USER_POOLS` é diferente de HTTP API com JWT authorizer. No REST, sem authorization scopes configurados no método, o token de identidade (ID token) autoriza com base nas claims; com scopes OAuth configurados, a validação usa access token e os scopes exigidos. A integração proxy REST disponibiliza claims em `event.requestContext.authorizer.claims`. A Lambda deriva `userId` exclusivamente da claim validada `sub`, e nunca aceita `userId` informado pelo cliente como identidade. [7] [8]

## 7. Componentes

- Tabela DynamoDB: `Records`.
- Chave primária: `userId` string / `itemId` string.
- Índice opcional: `status-index`, chave `status` string / `userId` string, projeção `ALL` para simplificar o laboratório.
- Capacidade: `PAY_PER_REQUEST`.
- Criptografia: SSE habilitada explicitamente com `AES256` (chave gerenciada pela AWS).
- TTL opcional: `expiresAt`, número em segundos Unix.
- Lambda consumidora: `RecordsApiFunction`, com acesso mínimo necessário à tabela.
- API: API Gateway REST API, Cognito User Pool tradicional e rotas `/records` e `/records/{id}`.

## 8. Requisitos

A chave primária exige os atributos de tipo string `userId` e `itemId`. Para criar o GSI, o atributo `status` também deve ser definido como string no esquema de criação. Defina em `AttributeDefinitions` apenas atributos de chaves da tabela e índices; não inclua `createdAt`, `title` ou `expiresAt` ali. As operações de gravação devem sempre incluir as duas chaves primárias. [1]

O valor de `itemId` usado no path `/records/{id}` deve ser mapeado pela Lambda para `itemId`. A leitura e a exclusão também devem usar o `userId` obtido da claim `sub`, e não de query string, path ou corpo JSON. Um `Query` no índice por `status` pode trazer itens de muitos usuários; a autorização/filtragem de ownership deve ser feita com desenho seguro na Lambda, ou não expor essa consulta a usuários finais.

## 9. Preparação

Defina placeholders da sessão no shell. Estes não são credenciais:

```bash
export AWS_REGION='us-east-1'
export TABLE_NAME='Records'
export AWS_PROFILE='<PERFIL_IAM_PLACEHOLDER>'
```

Se não usa perfil nomeado, retire `--profile "$AWS_PROFILE"` dos exemplos; mantenha o restante. O perfil deve ter permissões para criar e descrever a tabela, habilitar TTL e executar as operações de dados. Para workload, conceda à role de execução da Lambda somente operações necessárias em `Records` e, se adotado, no ARN de `status-index`. Não use credenciais de administrador na Lambda.

## 10. Instalação

Instale e configure AWS CLI v2 conforme o guia oficial e confirme acesso à conta. Não há pacote de servidor a instalar para DynamoDB. Para a função Lambda deste manual, Python 3.12 pode ser usado somente se aparecer como runtime suportado ao criar/atualizar a função na região e conta em uso; verifique a lista de runtimes atualmente suportados antes de escolher. [9]

Postman não é necessário para criar a tabela, mas será usado nos testes ponta a ponta depois que a API, Cognito e Lambda estiverem implantados. AWS CLI v2 aceita os argumentos JSON abaixo. Se o shell ou versão local apresentar problema com aspas, use a forma `file://` apontando para um arquivo JSON local, sem inserir segredos nele.

## 11. Configuração

No console AWS, selecione a região, abra **DynamoDB > Tables > Create table**, informe `Records`, partition key `userId` (String) e sort key `itemId` (String). Selecione **On-demand** / **Pay-per-request** como capacidade. Em configurações adicionais, mantenha criptografia em repouso habilitada, com chave gerenciada pela AWS, e habilite proteção contra exclusão para ambientes que não sejam descartáveis, quando disponível na tela. A nomenclatura dos painéis pode mudar; confirme os valores antes de criar.

Para adicionar o índice opcional, na configuração de índices secundários globais adicione `status-index`, com partition key `status` (String), sort key `userId` (String), e projeção `All` para o exemplo. Depois que a tabela estiver ativa, abra a configuração de TTL, habilite-o e indique `expiresAt`. Se TTL não faz parte da regra do produto, não o habilite.

## 12. Parametrização

| Parâmetro | Valor do capítulo | Finalidade |
|---|---|---|
| `AWS_REGION` | `us-east-1` | Região AWS de exemplo; placeholder explícito |
| `TABLE_NAME` | `Records` | Nome da tabela |
| `userId` | String | Partition key; valor da claim validada `sub` |
| `itemId` | String | Sort key; identificador exposto como `{id}` |
| `status-index` | Opcional | GSI para acesso por status |
| `status` | String | Partition key do GSI opcional |
| `expiresAt` | Opcional, Number | Expiração Unix epoch em segundos |
| `SSE` | `AES256` | Criptografia em repouso gerenciada pela AWS |

Altere nomes ou chaves somente antes de integrar a tabela com a Lambda. Chaves primárias não podem ser alteradas in-place; uma mudança de modelo exige migração para outra tabela e atualização coordenada da aplicação.

## 13. Exemplos

Item de exemplo, cujo `userId` é ilustrativo e nunca deve ser copiado da requisição do usuário:

```json
{
  "userId": {"S": "<COGNITO_SUB_DO_USUARIO_DE_TESTE>"},
  "itemId": {"S": "<ID_UNICO_DO_REGISTRO>"},
  "title": {"S": "Registro de teste"},
  "status": {"S": "OPEN"},
  "createdAt": {"S": "<TIMESTAMP_ISO8601_PLACEHOLDER>"},
  "expiresAt": {"N": "<EPOCH_SEGUNDOS_PLACEHOLDER>"}
}
```

O formato acima é o formato de baixo nível da AWS CLI (`S` string, `N` número). Não use o texto `<EPOCH_SEGUNDOS_PLACEHOLDER>` como valor literal numérico: substitua por número Unix válido ou retire o atributo se TTL não for utilizado.

## 14. CLI completo quando pertinente

Os comandos a seguir criam a tabela com o GSI opcional. `--billing-mode PAY_PER_REQUEST` seleciona on-demand; `--attribute-definitions` declara os tipos das chaves; `--key-schema` define a chave composta; `--global-secondary-indexes` cria o índice; `--sse-specification` explicita a criptografia; `--region` fixa região; `--profile` seleciona identidade CLI. [1]

```bash
aws dynamodb create-table \
  --table-name "$TABLE_NAME" \
  --attribute-definitions \
    AttributeName=userId,AttributeType=S \
    AttributeName=itemId,AttributeType=S \
    AttributeName=status,AttributeType=S \
  --key-schema \
    AttributeName=userId,KeyType=HASH \
    AttributeName=itemId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST \
  --global-secondary-indexes '[{"IndexName":"status-index","KeySchema":[{"AttributeName":"status","KeyType":"HASH"},{"AttributeName":"userId","KeyType":"RANGE"}],"Projection":{"ProjectionType":"ALL"}}]' \
  --sse-specification Enabled=true,SSEType=AES256 \
  --region "$AWS_REGION" \
  --profile "$AWS_PROFILE" \
  --no-cli-pager
```

Resultado esperado: resposta com `TableDescription` e estado inicial `CREATING`. A operação é assíncrona; aguarde a tabela ficar ativa:

```bash
aws dynamodb wait table-exists \
  --table-name "$TABLE_NAME" \
  --region "$AWS_REGION" \
  --profile "$AWS_PROFILE"
```

O waiter termina sem saída quando a tabela existe/está pronta. Confirme estado, modo, esquema, criptografia e índice:

```bash
aws dynamodb describe-table \
  --table-name "$TABLE_NAME" \
  --region "$AWS_REGION" \
  --profile "$AWS_PROFILE" \
  --query 'Table.{Name:TableName,Status:TableStatus,Keys:KeySchema,Billing:BillingModeSummary.BillingMode,Indexes:GlobalSecondaryIndexes[*].{Name:IndexName,Status:IndexStatus,Keys:KeySchema},SSE:SSEDescription.Status}' \
  --output json \
  --no-cli-pager
```

Espera-se `Status` igual a `ACTIVE`, `Billing` igual a `PAY_PER_REQUEST`, `SSE` habilitada e, se criado, índice `status-index` ativo.

Habilite TTL apenas se `expiresAt` será gravado como número Unix em segundos:

```bash
aws dynamodb update-time-to-live \
  --table-name "$TABLE_NAME" \
  --time-to-live-specification 'Enabled=true,AttributeName=expiresAt' \
  --region "$AWS_REGION" \
  --profile "$AWS_PROFILE" \
  --no-cli-pager

aws dynamodb describe-time-to-live \
  --table-name "$TABLE_NAME" \
  --region "$AWS_REGION" \
  --profile "$AWS_PROFILE" \
  --no-cli-pager
```

O status pode passar por `ENABLING`; verifique novamente até indicar `ENABLED`. Para desabilitar, use `Enabled=false` com `AttributeName=expiresAt`. TTL exige número epoch em segundos e a remoção é assíncrona, podendo levar dias após a expiração. [4]

Inserção CLI:

```bash
aws dynamodb put-item \
  --table-name "$TABLE_NAME" \
  --item '{"userId":{"S":"<COGNITO_SUB_DE_TESTE>"},"itemId":{"S":"<ID_UNICO_DO_REGISTRO>"},"title":{"S":"Registro de teste"},"status":{"S":"OPEN"},"createdAt":{"S":"<TIMESTAMP_ISO8601_PLACEHOLDER>"}}' \
  --condition-expression 'attribute_not_exists(userId) AND attribute_not_exists(itemId)' \
  --region "$AWS_REGION" \
  --profile "$AWS_PROFILE" \
  --no-cli-pager
```

Substitua os dois identificadores por valores de teste. A condição evita sobrescrever silenciosamente a mesma chave. Para experimentar TTL, use este comando alternativo e substitua o placeholder por um número Unix em segundos antes de executar:

```bash
aws dynamodb put-item \
  --table-name "$TABLE_NAME" \
  --item '{"userId":{"S":"<COGNITO_SUB_DE_TESTE>"},"itemId":{"S":"<ID_UNICO_DO_REGISTRO>"},"title":{"S":"Registro de teste"},"status":{"S":"OPEN"},"createdAt":{"S":"<TIMESTAMP_ISO8601_PLACEHOLDER>"},"expiresAt":{"N":"<EPOCH_NUMERICO_EM_SEGUNDOS>"}}' \
  --condition-expression 'attribute_not_exists(userId) AND attribute_not_exists(itemId)' \
  --region "$AWS_REGION" \
  --profile "$AWS_PROFILE" \
  --no-cli-pager
```


Consulta direta por chave:

```bash
aws dynamodb get-item \
  --table-name "$TABLE_NAME" \
  --key '{"userId":{"S":"<COGNITO_SUB_DE_TESTE>"},"itemId":{"S":"<ID_UNICO_DO_REGISTRO>"}}' \
  --consistent-read \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --no-cli-pager
```

`--consistent-read` solicita leitura fortemente consistente na tabela base. Consulte todos os itens de um usuário com `Query`, não `Scan`:

```bash
aws dynamodb query \
  --table-name "$TABLE_NAME" \
  --key-condition-expression 'userId = :uid' \
  --expression-attribute-values '{":uid":{"S":"<COGNITO_SUB_DE_TESTE>"}}' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --no-cli-pager
```

Consulta opcional no GSI:

```bash
aws dynamodb query \
  --table-name "$TABLE_NAME" --index-name status-index \
  --key-condition-expression '#st = :status AND userId = :uid' \
  --expression-attribute-names '{"#st":"status"}' \
  --expression-attribute-values '{":status":{"S":"OPEN"},":uid":{"S":"<COGNITO_SUB_DE_TESTE>"}}' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --no-cli-pager
```

A consulta ao GSI é eventualmente consistente e não concede autorização por usuário. Exclusão por chave:

```bash
aws dynamodb delete-item \
  --table-name "$TABLE_NAME" \
  --key '{"userId":{"S":"<COGNITO_SUB_DE_TESTE>"},"itemId":{"S":"<ID_UNICO_DO_REGISTRO>"}}' \
  --return-values ALL_OLD \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" --no-cli-pager
```

`ALL_OLD` devolve o item removido, se existia. Substitua placeholders por valores de laboratório. Em produção, a função deve usar `sub` validado como `userId`. Para criar sem GSI, remova a definição `status` e `--global-secondary-indexes` do comando de criação. Sem índice, não há consulta eficiente por status; não substitua por `Scan` em uma rota normal.

## 15. Código comentado quando pertinente

Boto3 representa números DynamoDB como `Decimal`; o codificador JSON padrão não serializa esse tipo. Exemplo ilustrativo de conversão:

```python
from decimal import Decimal
import json


def json_default(value):
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        # String preserva precisão; ajuste se o contrato exigir JSON number.
        return str(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")

# json.dumps(item, default=json_default)
```

Converter frações para `float` é possível, mas pode perder precisão. Teste a política escolhida. Na integração proxy REST, leia claims de `event.requestContext.authorizer.claims`, valide `sub` e derive dele `userId`. Nunca aceite a identidade do corpo ou query string como fonte de ownership. [8] [10]

## 16. Console

Em DynamoDB, selecione **Tables > Records** na região escolhida. Confirme `ACTIVE`, chave composta `userId`/`itemId`, capacidade on-demand, criptografia habilitada e, se configurado, GSI `status-index` ativo. Na área de TTL, confirme `expiresAt` e estado `ENABLED` quando aplicável.

Em **Explore table items**, crie item com as duas chaves String e atributos de teste. Consulte usando os dois valores de chave. Não grave sub de usuário real em experimento. Os nomes e a disposição dos controles podem variar; confira esquema e região antes de salvar.

## 17. Integrações

A role de execução da `RecordsApiFunction` deve receber apenas as ações DynamoDB usadas pela aplicação, limitadas ao ARN da tabela e, quando aplicável, do GSI. Ações típicas incluem `GetItem`, `PutItem`, `UpdateItem`, `DeleteItem` e `Query`; permita `DescribeTable` somente se o código precisar. Evite `dynamodb:*` e acesso a todas as tabelas.

O cliente chama API Gateway REST com `Authorization: Bearer <TOKEN_PLACEHOLDER>`. No REST, configure `COGNITO_USER_POOLS` no autorizador e selecione-o nos métodos. Sem scopes de autorização, a validação usa ID token; com scopes OAuth, o método usa access token e exige os scopes configurados. Isso é diferente do JWT authorizer de HTTP API. A integração proxy REST expõe claims em `event.requestContext.authorizer.claims`. [7] [8]

## 18. Segurança

A Lambda extrai `sub` das claims autenticadas, constrói todas as chaves com esse valor e aplica ownership em leitura, atualização e exclusão. Ignore ou rejeite `userId` do corpo, query, header ou path. Um `itemId` conhecido não deve permitir acesso a item alheio.

`AES256` habilita criptografia em repouso com chave gerenciada pela AWS; não significa CMK gerenciada pelo cliente. Se política exigir CMK, avalie políticas, permissões, rotação, custo e impacto de indisponibilidade antes da adoção. Criptografia não substitui IAM.

Ative proteção contra exclusão para tabelas importantes e controle mudanças por IaC e processos aprovados. TTL é expiração assíncrona, não mecanismo de revogação ou apagamento pontual: itens vencidos podem continuar consultáveis por algum tempo. Filtre logicamente expirados quando a regra de negócio exigir. [3] [4]

## 19. Testes

No CLI, crie e aguarde a tabela, insira item de laboratório, valide com `get-item`, consulte com `query`, teste o GSI se existir e exclua com `delete-item`. Faça uma consulta posterior para confirmar ausência. Teste TTL sem pressupor exclusão imediata.

No Postman, defina `baseUrl` como `https://<API_ID_PLACEHOLDER>.execute-api.us-east-1.amazonaws.com/<STAGE_PLACEHOLDER>` e `id` como `<ID_UNICO_DO_REGISTRO>`. Configure Bearer Token com `<ID_TOKEN_PLACEHOLDER>` se não houver scopes; com scopes OAuth, use `<ACCESS_TOKEN_PLACEHOLDER>` contendo o scope exigido. Nunca exporte tokens ou segredos em coleção compartilhada.

- `POST {{baseUrl}}/records` com `{"itemId":"<ID_UNICO_DO_REGISTRO>","title":"Teste","status":"OPEN"}`. Não envie `userId`; deve ser extraído de `sub`.
- `GET {{baseUrl}}/records` deve listar apenas os registros próprios.
- `GET {{baseUrl}}/records/{{id}}` deve acessar o próprio registro. Para ID alheio ou inexistente, responda conforme contrato seguro, por exemplo `404`.
- `DELETE {{baseUrl}}/records/{{id}}` deve apagar apenas registro próprio; valide com novo GET.
- Sem token e com token inválido/expirado, a chamada deve ser rejeitada pelo autorizador.
- Tente enviar `userId` de terceiro no corpo; a Lambda não pode operar sob essa identidade.

Os códigos HTTP exatos dependem do contrato da API. Postman testa o percurso API Gateway–Cognito–Lambda–DynamoDB; não acessa a tabela diretamente.

## 20. Validação

```bash
aws dynamodb describe-table \
  --table-name "$TABLE_NAME" --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query 'Table.{Status:TableStatus,Keys:KeySchema,Attributes:AttributeDefinitions,Billing:BillingModeSummary.BillingMode,SSE:SSEDescription.Status}' \
  --output json --no-cli-pager
```

Confirme `ACTIVE`, chaves corretas, `PAY_PER_REQUEST` e criptografia. Verifique TTL com `describe-time-to-live`; `ENABLING` pode anteceder `ENABLED`. Teste com dois usuários Cognito diferentes para confirmar isolamento. Repita `get-item` com as chaves exatas do item para validar persistência.

## 21. Troubleshooting

- **`ResourceInUseException`**: tabela já existe ou está criando. Use `describe-table`; não apague recurso existente sem autorização.
- **`ResourceNotFoundException`**: confira nome, conta, perfil e região; recursos são regionais.
- **`ValidationException`**: revise tipos String das chaves, ordem HASH antes de RANGE e definições de chaves do GSI. Não defina atributos comuns em `AttributeDefinitions`.
- **GSI ausente ou indisponível**: aguarde estado `ACTIVE`, confirme `IndexName`; itens sem `status` não aparecem no índice.
- **`AccessDeniedException`**: confira principal via `get-caller-identity`, política IAM, ARN, região e permissão para ARN do índice.
- **`ConditionalCheckFailedException`**: a chave composta já existe; escolha `itemId` novo ou implemente atualização explícita.
- **TTL sem remoção imediata**: esperado. Verifique status, nome do atributo e tipo Number Unix em segundos; a limpeza pode levar dias.
- **Falha serializando `Decimal`**: use conversor explícito e testes de precisão.
- **401/403 na API**: verifique User Pool, tipo de token, scopes, autorizador aplicado ao método e implantação do stage.
- **Vazamento entre usuários**: interrompa exposição, corrija ownership na Lambda para usar `sub`, audite acesso e teste com usuários distintos. Índice não faz autorização.

## 22. Boas práticas

Modele a tabela a partir das consultas concretas; use `Query` pela partition key e evite `Scan` em rotas usuais. Crie GSI somente para padrão de consulta necessário e avalie projeção, consistência e custo. Valide campos, limite tamanho de entrada e use condições de escrita contra sobrescrita acidental.

Prefira infraestrutura como código e mudanças revisáveis em ambientes compartilhados. Separe laboratório, homologação e produção. On-demand não significa custo zero nem ausência de limites; monitore uso e custos. TTL não substitui autorização ou exclusão exata.

## 23. Operação

Registre ambiente, região, ARN, capacidade, criptografia, TTL, índices e responsáveis. Monitore latência, erros de throttling, consumo/custo e erros da Lambda. Defina política de backup e recuperação conforme objetivos organizacionais e teste a restauração fora de produção.

Antes de excluir tabela de laboratório, confirme conta e região e preserve dados necessários. Exclusão remove dados; não a use como troubleshooting de rotina. Em produção, exija aprovação e salvaguardas explícitas.

## 24. Checklist

- [x] Conta, perfil e região conferidos.
- [x] `Records` está `ACTIVE` com PK `userId` String e SK `itemId` String.
- [x] Billing mode `PAY_PER_REQUEST` e criptografia habilitada.
- [x] GSI `status-index` ativo somente se necessário.
- [x] TTL opcional configurado como `expiresAt` numérico em epoch segundos.
- [x] Inserção, leitura, query e exclusão testadas em laboratório.
- [x] Role Lambda limitada a tabela/índice necessários.
- [x] Ownership sempre derivado da claim validada `sub`.
- [x] Isolamento testado com dois usuários.
- [x] Serialização de `Decimal` coberta por teste.
- [x] Postman usa placeholders e token protegido.

## 25. Referências oficiais

1. AWS CLI `create-table`:
<br>https://docs.aws.amazon.com/cli/latest/reference/dynamodb/create-table.html
<br>

2. Criar tabela DynamoDB:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/getting-started-step-1.html
<br>

3. Criptografia em repouso:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/EncryptionAtRest.html
<br>

4. TTL DynamoDB:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html
<br>

5. GSI com CLI:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GCICli.html
<br>

6. Capacidade sob demanda:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/on-demand-capacity-mode.html
<br>

7. Cognito User Pools para API Gateway REST:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

8. Integração proxy Lambda REST:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

9. Runtimes Lambda:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

10. Boto3 DynamoDB Table:
<br>https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/dynamodb/table/index.html
<br>

11. Postman Bearer Token:
<br>https://learning.postman.com/docs/sending-requests/authorization/authorization-types/
<br>

12. AWS CLI `update-time-to-live`:
<br>https://docs.aws.amazon.com/cli/latest/reference/dynamodb/update-time-to-live.html
<br>

## 26. Conclusão

A tabela `Records` com chave composta organiza registros por usuário; on-demand simplifica a capacidade inicial. Criptografia protege dados em repouso e TTL permite expiração eventual, mas a proteção de cada item depende da Lambda. Antes de liberar `/records` e `/records/{id}`, valide ownership baseado exclusivamente em `sub`, permissões IAM mínimas, serialização de `Decimal` e testes com mais de um usuário.

**Fim do capítulo 04.**

> Todos os valores entre `<...>` são placeholders e precisam ser substituídos por valores de teste apropriados; não são credenciais válidas.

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
