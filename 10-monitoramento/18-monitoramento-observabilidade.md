# 18. Monitoramento, logs e observabilidade

## 18.1 Título

**Capítulo 18 — Monitoramento, logs e observabilidade** da API REST Serverless `records`, composta por Amazon Cognito User Pool, API Gateway REST API, Lambda Python `RecordsApiFunction` e tabela DynamoDB `Records`.

## 18.2 Objetivos

Ao final, a equipe terá habilitado logs de aplicação e de acesso, métricas padrão, tracing distribuído e alarmes operacionais. Também poderá correlacionar uma solicitação de `/records` ou `/records/{id}` desde o cliente Postman até a Lambda e o DynamoDB, sem expor tokens, conteúdo sensível ou identificadores pessoais nos registros.

Observabilidade não substitui autorização. A Lambda deve obter `userId` exclusivamente da claim `sub` validada pelo autorizador Cognito e aplicar ownership em toda leitura ou gravação. Nunca use `userId` fornecido no corpo, query string ou cabeçalho pelo cliente.

## 18.3 Pré-requisitos

São necessários uma conta AWS, AWS CLI v2 configurada com identidade autorizada, região `us-east-1` como placeholder substituível, uma REST API com stage implantado, o autorizador Cognito User Pools e a função `RecordsApiFunction`. A tabela `Records` usa `userId` (partition key string) e `itemId` (sort key string); `status-index` é opcional.

Para executar os exemplos, substitua cada valor entre `<...>` por identificador real do seu ambiente. Os valores não são credenciais reais. Requerem-se permissões para CloudWatch, CloudWatch Logs, Lambda, API Gateway, IAM e X-Ray conforme o procedimento usado. Em laboratório, use uma conta de teste. Em produção, mudanças de logging e tracing devem passar por revisão de segurança e custo.

Verifique o runtime antes de implantar: os exemplos de código são compatíveis com Python 3.12, mas confirme na documentação de runtimes Lambda atualmente suportados e na região de destino. Não interprete esta menção como garantia de disponibilidade futura.

## 18.4 Introdução

Monitoramento reúne sinais operacionais. Logs registram eventos detalhados; métricas agregam contagens, taxas e latências; alarmes notificam quando um indicador ultrapassa um limite; tracing ajuda a localizar a etapa lenta ou com falha em uma requisição distribuída. CloudWatch atende logs, métricas, dashboards e alarmes. X-Ray permite inspecionar traces e mapas de serviço. Postman ajuda a reproduzir chamadas e a observar a resposta, mas seu console não é o repositório de logs de produção.

## 18.5 Conceitos

**Invocations** mede invocações da Lambda; **Errors** conta invocações que terminaram em erro; **Throttles** conta invocações recusadas por limite de concorrência; **Duration** mede duração, incluindo média e percentis; **ConcurrentExecutions** representa concorrência. Para API Gateway REST, acompanhe `Count`, `4XXError`, `5XXError`, `Latency` e `IntegrationLatency`. A latência total inclui o processamento do Gateway; a latência de integração ajuda a isolar o backend. DynamoDB publica automaticamente métricas como `ThrottledRequests`, eventos de throttling, consumo de capacidade e `SuccessfulRequestLatency`.

Uma métrica pode não emitir datapoints quando não há atividade. Configure alarmes para tratar dados ausentes conscientemente; `notBreaching` evita alarmes falsos por silêncio, mas não detecta indisponibilidade sem tráfego. Monitore disponibilidade ponta a ponta com tráfego sintético apenas se isso fizer parte de uma solução aprovada.

Logs estruturados são registros JSON com campos pesquisáveis. Tracing é amostrado: ausência de trace para uma requisição não prova que ela não ocorreu. Métricas padrão são agregadas e não devem carregar dimensões de alta cardinalidade como `itemId`, `userId` ou `requestId`.

## 18.6 Arquitetura

```mermaid
flowchart LR
  C[Cliente / Postman] -->|HTTPS + token Cognito| G[API Gateway REST]
  G -->|proxy integration| L[Lambda RecordsApiFunction]
  L -->|chaves userId e itemId| D[(DynamoDB Records)]
  G -->|access/execution logs e métricas| CW[CloudWatch]
  L -->|JSON logs e métricas| CW
  D -->|métricas do serviço| CW
  G -. trace amostrado .-> X[X-Ray]
  L -. trace amostrado .-> X
  CW --> A[CloudWatch Alarms]
```

O autorizador Cognito User Pools de uma REST API não é o JWT authorizer de HTTP API. Sem authorization scopes, o autorizador REST valida um ID token; quando há scopes OAuth configurados, valida um access token. Em integração proxy REST, claims são entregues à Lambda em `event.requestContext.authorizer.claims`. Preserve essa configuração já existente e inspecione apenas claims necessárias.

## 18.7 Componentes

A Lambda escreve no grupo `/aws/lambda/RecordsApiFunction` e publica métricas no namespace `AWS/Lambda`. API Gateway REST envia métricas para `AWS/ApiGateway`; a dimensão recomendada inclui `ApiName` e `Stage`. Logs de acesso ficam em grupo escolhido pela equipe, e logs de execução, se habilitados, em grupos associados à API/stage. DynamoDB usa `AWS/DynamoDB`, com `TableName=Records` e, quando aplicável, `GlobalSecondaryIndexName=status-index`. X-Ray recebe traces amostrados quando tracing está habilitado e a role tem permissões necessárias.

## 18.8 Requisitos

Defina antes da implantação: retenção de logs, responsável e canal de alerta, limites de latência e erro por ambiente, política de acesso a logs e estratégia de mascaramento. CloudWatch Logs pode conter dados confidenciais se a aplicação os registrar; não registre tokens, cabeçalhos `Authorization`, corpos completos nem dados pessoais desnecessários. Controle retenção para limitar exposição e custo. Em produção, defina limites conforme SLO e histórico, em vez de copiar limiares de laboratório.

## 18.9 Preparação

Configure shell com placeholders e confirme identidade e região:

```bash
export AWS_REGION="us-east-1"
export FUNCTION_NAME="RecordsApiFunction"
export TABLE_NAME="Records"
export API_ID="<REST_API_ID>"
export STAGE="<STAGE_NAME>"
export API_NAME="<API_NAME>"
aws sts get-caller-identity
aws configure get region
aws lambda get-function-configuration --function-name "$FUNCTION_NAME" --region "$AWS_REGION"
aws apigateway get-stage --rest-api-id "$API_ID" --stage-name "$STAGE" --region "$AWS_REGION"
aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$AWS_REGION"
```

Resultado esperado: identidade autorizada, função e stage existentes e tabela `Records` ACTIVE. `ResourceNotFoundException` normalmente significa nome/região incorretos. `AccessDenied` exige revisar a policy do principal, sem ampliar permissões indiscriminadamente. O comando `get-stage` confirma configuração do stage, não necessariamente se a URL pública funciona.

## 18.10 Instalação

Não há agente obrigatório para logs e métricas básicas: Lambda, API Gateway e DynamoDB integram-se ao CloudWatch. O exemplo deste capítulo usa módulos padrão do Python. Para métricas personalizadas em grande escala, avalie Embedded Metric Format ou AWS Lambda Powertools para Python, acrescentando dependências e testes ao pacote de implantação; não instale biblioteca apenas para gerar logs JSON se os controles nativos satisfizerem o requisito.

## 18.11 Configuração

### Lambda: JSON, nível INFO e retenção

Configure controles avançados da função. A opção JSON aplica formato estruturado às mensagens emitidas pelo logger padrão Python. Definir duração de retenção é uma escolha deliberada; 30 dias é apenas um exemplo de laboratório e deve ser ajustado à política da organização.

```bash
aws lambda update-function-configuration \
  --function-name "$FUNCTION_NAME" \
  --logging-config LogFormat=JSON,ApplicationLogLevel=INFO,SystemLogLevel=WARN \
  --region "$AWS_REGION"
```

A role de execução precisa de permissões de escrita em CloudWatch Logs. Em geral, associe uma policy mínima equivalente a `AWSLambdaBasicExecutionRole` ou policy própria restrita ao grupo de logs. Não anexe policies de administração.

```bash
aws logs put-retention-policy \
  --log-group-name "/aws/lambda/$FUNCTION_NAME" \
  --retention-in-days 30 \
  --region "$AWS_REGION"
```

Se o grupo ainda não existir, invoque a função ou crie-o antes com `aws logs create-log-group`. Em produção, escolha retenção conforme requisitos legais e operacionais. O `update-function-configuration` pode levar tempo para concluir; valide novamente com `get-function-configuration` e aguarde estado `Successful`.

### API Gateway REST: role para CloudWatch Logs

A conta/região deve ter a role de CloudWatch Logs do API Gateway configurada. O ARN da role é específico da conta; não invente nem reutilize ARN de outra conta. Um administrador configura `cloudWatchRoleArn` via `apigateway update-account`; a role deve permitir publicação de logs por API Gateway (policy gerenciada AWS apropriada ou equivalente restrita).

```bash
export ACCOUNT_ID="<AWS_ACCOUNT_ID>"
export APIGW_LOG_ROLE_ARN="arn:aws:iam::<AWS_ACCOUNT_ID>:role/<APIGATEWAY_CLOUDWATCH_ROLE>"
aws apigateway update-account \
  --patch-operations op=replace,path=/cloudwatchRoleArn,value="$APIGW_LOG_ROLE_ARN" \
  --region "$AWS_REGION"
```

Pré-requisito: role já criada, trust policy permitindo `apigateway.amazonaws.com` e permissão de publicação em Logs. Resultado esperado: a configuração da conta retorna o ARN. Se `AccessDenied` ou erro de role, corrija trust/permissions com administrador IAM; não torne a role assumível por qualquer principal.

### Habilitar access logs no stage

Escolha um formato JSON de access log. API Gateway exige que o formato inclua `$context.requestId` ou `$context.extendedRequestId`; o exemplo contém ambos, além de status, método, rota e integração. Não inclua token, cabeçalho Authorization ou corpo. Primeiro crie grupo na mesma região e obtenha ARN:

```bash
export API_LOG_GROUP="/aws/apigateway/records-$STAGE-access"
aws logs create-log-group --log-group-name "$API_LOG_GROUP" --region "$AWS_REGION" 2>/dev/null || true
aws logs put-retention-policy --log-group-name "$API_LOG_GROUP" --retention-in-days 30 --region "$AWS_REGION"
export API_LOG_GROUP_ARN="$(aws logs describe-log-groups --log-group-name-prefix "$API_LOG_GROUP" --region "$AWS_REGION" --query 'logGroups[0].arn' --output text)"
```

Configure o stage. O JSON abaixo é um valor de shell para CLI; valide a interpolação e ajuste política de retenção:

```bash
export ACCESS_FORMAT='{"requestId":"$context.requestId","extendedRequestId":"$context.extendedRequestId","ip":"$context.identity.sourceIp","requestTime":"$context.requestTime","httpMethod":"$context.httpMethod","resourcePath":"$context.resourcePath","status":"$context.status","protocol":"$context.protocol","responseLength":"$context.responseLength","integrationStatus":"$context.integration.status","integrationLatency":"$context.integration.latency"}'
aws apigateway update-stage \
  --rest-api-id "$API_ID" --stage-name "$STAGE" \
  --patch-operations \
    "op=replace,path=/accessLogSettings/destinationArn,value=$API_LOG_GROUP_ARN" \
    "op=replace,path=/accessLogSettings/format,value=$ACCESS_FORMAT" \
  --region "$AWS_REGION"
```

Se `accessLogSettings` não existir e `replace` falhar, use `op=add` para os campos do stage conforme estado retornado por `get-stage`. Valide configuração: `aws apigateway get-stage --rest-api-id "$API_ID" --stage-name "$STAGE" --region "$AWS_REGION"`. Use `aws apigateway get-account --region "$AWS_REGION"` para verificar role. Reimplante a API se outras alterações de recursos/métodos ainda não tiverem sido implantadas; a configuração do stage é aplicada diretamente.

### Métricas detalhadas API Gateway

Métricas padrão de API Gateway são enviadas automaticamente. Para séries por método/recurso/stage, habilite métricas detalhadas nos method settings do stage. Isso pode elevar custo e cardinalidade; ative somente as dimensões necessárias. Exemplo para todos os métodos:

```bash
aws apigateway update-stage \
  --rest-api-id "$API_ID" --stage-name "$STAGE" \
  --patch-operations op=replace,path='/*/*/metrics/enabled',value=true \
  --region "$AWS_REGION"
```

O wildcard seleciona recursos e métodos na configuração do stage. Confirme pelo `get-stage`; caso o patch seja rejeitado, inspecione `methodSettings` e aplique ao caminho específico `/<resource-path>/<HTTP_VERB>/metrics/enabled` com escape apropriado. Os nomes das métricas e dimensões dependem das métricas habilitadas; consulte namespace `AWS/ApiGateway` antes de criar alarmes por dimensão.

### X-Ray

Ative tracing no stage REST e active tracing na Lambda separadamente. A role da função precisa de `xray:PutTraceSegments` e `xray:PutTelemetryRecords`; prefira policy mínima aprovada, ou a policy gerenciada documentada `AWSXRayDaemonWriteAccess` quando adequada. Active tracing é amostrado; não presuma que toda chamada gere trace.

```bash
aws apigateway update-stage \
  --rest-api-id "$API_ID" --stage-name "$STAGE" \
  --patch-operations op=replace,path=/tracingEnabled,value=true \
  --region "$AWS_REGION"
aws lambda update-function-configuration \
  --function-name "$FUNCTION_NAME" \
  --tracing-config Mode=Active \
  --region "$AWS_REGION"
```

Em algumas configurações, o primeiro `replace` precisa ser `add`; confira `get-stage`. A ativação da Lambda pode levar tempo para propagar. Em produção avalie amostragem, custo e governança de dados; não capture payloads sensíveis como metadados de trace.

## 18.12 Parametrização

Mantenha região, nome de API, stage, função, grupo de logs, período de retenção e limiares em parâmetros de ambiente/infraestrutura, não duplicados em scripts manuais. Use `dev`, `test` e `prod` com grupos e alarmes separados. Não crie dimensão de métrica por usuário ou item. Um trace/request ID serve para investigação pontual em logs, não para dimensão métrica.

## 18.13 Exemplos

### Indicadores e alarmes iniciais

Comece com: taxa de erros Lambda, throttles Lambda, erros 5xx API Gateway, p95 de latência API, falhas de autorização 4xx acompanhadas como tendência (não necessariamente pager), throttling DynamoDB e latência de integração. Os limites abaixo são exemplos de laboratório, não SLOs recomendados universalmente.

Configure SNS previamente para entregar notificações; substitua `TOPIC_ARN` por ARN válido e assine/ confirme o endpoint. Sem `--alarm-actions`, o alarme muda de estado mas não notifica.

```bash
export TOPIC_ARN="<SNS_TOPIC_ARN>"
aws cloudwatch put-metric-alarm \
  --alarm-name "records-lambda-errors-$STAGE" \
  --namespace AWS/Lambda --metric-name Errors \
  --dimensions Name=FunctionName,Value="$FUNCTION_NAME" \
  --statistic Sum --period 300 --evaluation-periods 2 --datapoints-to-alarm 2 \
  --threshold 1 --comparison-operator GreaterThanOrEqualToThreshold \
  --treat-missing-data notBreaching --alarm-actions "$TOPIC_ARN" \
  --region "$AWS_REGION"

aws cloudwatch put-metric-alarm \
  --alarm-name "records-lambda-throttles-$STAGE" \
  --namespace AWS/Lambda --metric-name Throttles \
  --dimensions Name=FunctionName,Value="$FUNCTION_NAME" \
  --statistic Sum --period 300 --evaluation-periods 1 \
  --threshold 1 --comparison-operator GreaterThanOrEqualToThreshold \
  --treat-missing-data notBreaching --alarm-actions "$TOPIC_ARN" \
  --region "$AWS_REGION"
```

API Gateway usa dimensão combinada, por exemplo `ApiName` e `Stage`; verifique em CloudWatch Metrics se a sua série usa `ApiName` ou `ApiId` antes da criação. Exemplo típico por nome:

```bash
aws cloudwatch put-metric-alarm \
  --alarm-name "records-api-5xx-$STAGE" \
  --namespace AWS/ApiGateway --metric-name 5XXError \
  --dimensions Name=ApiName,Value="$API_NAME" Name=Stage,Value="$STAGE" \
  --statistic Sum --period 300 --evaluation-periods 2 --datapoints-to-alarm 2 \
  --threshold 1 --comparison-operator GreaterThanOrEqualToThreshold \
  --treat-missing-data notBreaching --alarm-actions "$TOPIC_ARN" \
  --region "$AWS_REGION"
```

Alarme de p95 é viável quando a série oferece percentis e datapoints suficientes; confirme a métrica `Latency`/dimensões no console. Exemplo de configuração, após validar a série:

```bash
aws cloudwatch put-metric-alarm \
  --alarm-name "records-api-latency-p95-$STAGE" \
  --namespace AWS/ApiGateway --metric-name Latency \
  --dimensions Name=ApiName,Value="$API_NAME" Name=Stage,Value="$STAGE" \
  --extended-statistic p95 --period 300 --evaluation-periods 3 \
  --threshold 2000 --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching --alarm-actions "$TOPIC_ARN" \
  --region "$AWS_REGION"
```

`2000` representa milissegundos no exemplo, não um alvo universal. Para DynamoDB, as métricas de throttling podem existir na dimensão tabela e/ou índice. Primeiro liste as séries disponíveis e selecione a dimensão correta:

```bash
aws cloudwatch list-metrics --namespace AWS/DynamoDB --metric-name ThrottledRequests --region "$AWS_REGION"
aws cloudwatch put-metric-alarm \
  --alarm-name "records-dynamodb-throttles-$STAGE" \
  --namespace AWS/DynamoDB --metric-name ThrottledRequests \
  --dimensions Name=TableName,Value="$TABLE_NAME" \
  --statistic Sum --period 300 --evaluation-periods 1 \
  --threshold 1 --comparison-operator GreaterThanOrEqualToThreshold \
  --treat-missing-data notBreaching --alarm-actions "$TOPIC_ARN" \
  --region "$AWS_REGION"
```

Para alarmes em GSI, use também dimensão `GlobalSecondaryIndexName=status-index` somente se a métrica for publicada com essa combinação. `list-metrics` pode não retornar métricas que não tiveram atividade recente. Verifique métricas no console e ajuste alarmes, evitando alarmes permanentemente `INSUFFICIENT_DATA` causados por dimensão incorreta.

### Consulta de métricas por CLI

```bash
aws cloudwatch get-metric-statistics \
  --namespace AWS/Lambda --metric-name Duration \
  --dimensions Name=FunctionName,Value="$FUNCTION_NAME" \
  --start-time "$(date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%SZ)" \
  --end-time "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --period 300 --statistics Average Maximum \
  --region "$AWS_REGION"
```

`get-metric-statistics` retorna datapoints fora de ordem cronológica; a ausência de datapoints pode significar ausência de tráfego ou dimensão errada. Para exploração mais rica, use CloudWatch Metrics/Metric Insights e confirme nome/dimensões na documentação.

## 18.14 CLI completo quando pertinente

Conjunto mínimo de investigação:

```bash
# Estado da conta e recursos
aws sts get-caller-identity
aws lambda get-function-configuration --function-name "$FUNCTION_NAME" --region "$AWS_REGION"
aws apigateway get-account --region "$AWS_REGION"
aws apigateway get-stage --rest-api-id "$API_ID" --stage-name "$STAGE" --region "$AWS_REGION"
aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$AWS_REGION"

# Grupos e streams recentes
aws logs describe-log-groups --log-group-name-prefix "/aws/lambda/$FUNCTION_NAME" --region "$AWS_REGION"
aws logs tail "/aws/lambda/$FUNCTION_NAME" --since 1h --follow --region "$AWS_REGION"

# Eventos via filtro textual (não inclua tokens em padrões/saída)
aws logs filter-log-events \
  --log-group-name "/aws/lambda/$FUNCTION_NAME" \
  --start-time "$(($(date -u -d '1 hour ago' +%s) * 1000))" \
  --filter-pattern '"ERROR"' --region "$AWS_REGION"

# Alarmes
aws cloudwatch describe-alarms --alarm-name-prefix "records-" --region "$AWS_REGION"
```

`logs tail --follow` permanece aberto até interrupção com Ctrl+C. `filter-log-events` usa epoch em milissegundos. O filtro textual depende do formato e conteúdo do log; para JSON use filtros JSON do CloudWatch Logs Insights quando necessário. O comando não substitui controle de acesso nem mascaramento.

## 18.15 Código comentado

Exemplo ilustrativo do padrão de logging em uma handler proxy REST. Integre-o à implementação existente e mantenha a conversão de `Decimal` já necessária para saída DynamoDB; não troque tratamento de negócio nem resposta HTTP do capítulo de API. Python 3.12 é a versão-alvo deste exemplo somente após confirmar runtime suportado. O runtime deve estar configurado com JSON logging; logging nativo com `extra` permite campos pesquisáveis. Não logue evento completo porque pode conter claims, cabeçalhos e payload.

```python
import json
import logging
from decimal import Decimal

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def json_default(value):
    # DynamoDB boto3 devolve Decimal; converta sem deixar json.dumps falhar.
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def lambda_handler(event, context):
    # REST API Cognito User Pools authorizer em integração proxy.
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("claims", {})
    )
    user_id = claims.get("sub")
    if not user_id:
        logger.warning("missing_authenticated_subject", extra={
            "route": event.get("resource"),
            "http_method": event.get("httpMethod"),
            "request_id": getattr(context, "aws_request_id", None),
        })
        return {"statusCode": 401, "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"message": "Não autenticado"})}

    # Correlação útil, sem userId, tokens, body nem claims completas.
    logger.info("request_received", extra={
        "route": event.get("resource"),
        "http_method": event.get("httpMethod"),
        "request_id": getattr(context, "aws_request_id", None),
    })

    try:
        # A lógica real consulta Records por userId vindo somente da claim sub.
        # Nunca substitua user_id por event.body/queryStringParameters.userId.
        result = {"userId": user_id, "itemId": "<ITEM_ID>"}
        response_body = json.dumps(result, default=json_default)
        logger.info("request_succeeded", extra={"route": event.get("resource")})
        return {"statusCode": 200, "headers": {"Content-Type": "application/json"},
                "body": response_body}
    except Exception:
        # Registre traceback no CloudWatch; mensagem interna não deve voltar ao cliente.
        logger.exception("request_failed", extra={"route": event.get("resource")})
        return {"statusCode": 500, "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"message": "Erro interno"})}
```

Nota: em implementação real, `user_id` só deve ser usado após o evento ter sido validado pelo fluxo de autenticação esperado. O código é um exemplo de instrumentação, não implementação completa de CRUD. `Decimal` convertido em float pode perder precisão para valores decimais muito grandes; para campos monetários ou precisão exata, serialize como string ou defina conversão tipada compatível com o contrato da API. O padrão de respostas e exceções deve evitar transformar erros de validação esperados em 500.

## 18.16 Console

No CloudWatch Console, escolha **Metrics > All metrics** e examine `AWS/Lambda`, `AWS/ApiGateway` e `AWS/DynamoDB`; confira dimensões antes de alarmar. Em **Logs > Log groups**, abra `/aws/lambda/RecordsApiFunction` e o grupo de access logs do stage. Em **Logs Insights**, filtre por `requestId`, status ou rota; faça consultas com janela temporal adequada. Em **Alarms**, confirme estado, histórico e ações configuradas. No X-Ray, examine traces amostrados e service map.

No API Gateway Console, abra a REST API, selecione o stage e revise logging, métricas detalhadas e tracing. Na Lambda Console, confira **Monitoring and operations tools**, logging e tracing. Mudanças no console precisam ser reproduzidas na infraestrutura como código adotada, para evitar drift.

## 18.17 Integrações

### Logs Insights

Uma consulta inicial para logs JSON Lambda:

```sql
fields @timestamp, level, message, requestId, route, http_method
| filter level = "ERROR" or message = "request_failed"
| sort @timestamp desc
| limit 100
```

Access log do API Gateway tem estrutura configurada pelo formato escolhido e pode ser consultado no respectivo grupo. Evite exportar registros para sistemas externos sem política de retenção, residência e acesso definida.

### Postman

Use uma variável `baseUrl` com URL placeholder conspícua (`https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>`) e token válido de ambiente de teste. Envie `GET /records` e `GET /records/<ITEM_ID>` conforme as rotas existentes. Compare status e latência de resposta com access logs e métricas. Nunca salve tokens reais em coleção compartilhada, exemplo público ou exportação. O console Postman exibe detalhes da solicitação localmente e pode mostrar headers/variáveis; trate-o como dado sensível. Ele não substitui CloudWatch nem prova que uma chamada alcançou a Lambda.

## 18.18 Segurança

Não registre `Authorization`, refresh/access/ID tokens, corpo integral da requisição, dados pessoais, senhas ou chaves. Não envie claims completas ao logger. Use campos de baixa sensibilidade: rota lógica, método, status, request ID, duração e categoria de erro. A claim `sub` pode ser identificável dentro da organização e deve ser omitida ou pseudonimizada conforme política. Limite IAM para leitura de logs e administração de alarmes; audite exportações e retenção. Logs de API Gateway devem conter request IDs para correlação, mas não dados de usuário.

Não trate IP de cliente como identificador confiável de usuário. Access logs e traces podem conter metadados operacionais; defina acesso e retenção. Logs de execução do API Gateway podem incluir informações detalhadas: use apenas se necessários e configure data tracing desativado em produção, salvo justificativa formal e plano contra exposição. O tracing amostrado também não autoriza incluir dados de payload.

## 18.19 Testes

Em laboratório, faça uma chamada autenticada bem-sucedida para `/records` e outra para `/records/<ITEM_ID>`. Faça também um caso sem token (espera-se rejeição pelo autorizador antes da Lambda) e um caso de token inválido. Confirme que nenhum log contém token nem corpo. Exercite erro controlado em ambiente de teste para verificar métricas `Errors`/`5XXError` e logs; não provoque falha em produção.

Para verificar acesso a um item pertencente a outra identidade, use dois usuários de teste. A Lambda deve negar ou ocultar o recurso conforme contrato, pois ownership é lógica de negócio. Um `userId` malicioso no corpo/query não deve alterar o escopo. Verifique conversão de `Decimal` na resposta JSON. Confirme alarmes e notificações por teste SNS autorizado; não use falsos erros reais em ambiente produtivo.

## 18.20 Validação

Após configuração, confirme:

1. `get-function-configuration` mostra logging JSON, nível pretendido e tracing ativo, se habilitado.
2. `/aws/lambda/RecordsApiFunction` recebe evento estruturado após invocação.
3. `get-stage` mostra access log destination/format, métricas e tracing conforme escolha.
4. O grupo de API Gateway recebe registros com request IDs e sem credenciais.
5. Métricas aparecem com dimensões esperadas; um dashboard não deve depender de `userId` ou `itemId` como dimensão.
6. Alarmes estão `OK` ou `INSUFFICIENT_DATA` coerente com a atividade, e notificações chegaram ao destino de teste.
7. X-Ray apresenta traces apenas para requisições amostradas; ausência isolada de trace não é falha de configuração.
8. DynamoDB publica métricas da tabela e do GSI opcional quando aplicável.

## 18.21 Troubleshooting

**Nenhum log da Lambda:** confirme que a função foi invocada, região e grupo corretos, e permissões `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents` na execution role. Erro `AccessDenied` requer correção restrita da role; grupo ausente pode ser criado explicitamente.

**API Gateway não grava access logs:** verifique `cloudWatchRoleArn` da conta/região, trust da role, destino existente na mesma região, formato com request ID e configuração do stage. Se a role for trocada, confirme propagação. `get-stage` e `get-account` ajudam a localizar configuração ausente.

**Logs existem, mas estão em texto:** `print()` continua texto mesmo com formato JSON. Use `logging` padrão e confirme logging config suportada pelo runtime. Formato JSON da Lambda não transforma texto arbitrário em campos estruturados.

**Alarme sem dados:** verifique atividade recente, período, namespace, nome da métrica e todas as dimensões. Para API Gateway, confira `ApiName`/`Stage` ou dimensões detalhadas; para DynamoDB, confirme dimensão de índice. Não altere `treat-missing-data` para `breaching` sem avaliar tráfego intermitente.

**Alarme não notifica:** confirme ARN SNS, subscription confirmada, ações habilitadas e permissões necessárias. Examine `describe-alarms` e o histórico de estados. Um alarme em `INSUFFICIENT_DATA` não é um disparo de threshold.

**Não há traces:** active tracing deve estar habilitado na Lambda e stage se aplicável; verifique permissões X-Ray, região e amostragem. X-Ray não captura 100% dos requests. Erros de autorização que não invocam a Lambda não terão segmento de função.

**Latência alta:** compare API Gateway `Latency` com `IntegrationLatency`; se integração domina, investigue duração Lambda, cold starts, chamadas DynamoDB e throttling. Se diferença domina, examine gateway, rede, autorização e cliente. Correlacione por request ID e trace quando disponível.

**Muitos 4xx:** separe falhas esperadas de autorização Cognito, validação e rota inexistente. Não classifique 4xx automaticamente como indisponibilidade. **Muitos 5xx:** correlacione logs Lambda, `Errors`, integração e throttling; evite registrar detalhes internos na resposta ao cliente.

## 18.22 Boas práticas

Estabeleça indicadores acionáveis com proprietário, severidade, janela e runbook. Use taxa de erro e percentis para APIs com tráfego suficiente; para baixo volume, combine contagens com inspeção e sintéticos aprovados. Um alarme deve levar a ação, não apenas gerar ruído. Revise thresholds com dados reais e sazonalidade.

Use JSON consistente e nomes de campos estáveis; registre início/fim ou evento sem duplicação excessiva. Propague request ID apenas como correlação; não aceite cabeçalho do cliente como identidade autenticada. Métricas personalizadas devem ter cardinalidade controlada. Avalie custo de logs, métricas detalhadas, retenção e tracing antes de habilitar em produção. Prefira provisionamento declarativo e revisão de alterações.

## 18.23 Operação

Na triagem, determine intervalo UTC, stage e rota afetados; confirme estado de alarmes; compare 5xx e latência do Gateway; investigue `Errors`, `Throttles` e `Duration` Lambda; confira DynamoDB throttles e latência; então siga request ID nos access logs e trace amostrado. Preserve evidência necessária sem copiar dados sensíveis para tickets.

Após mitigação, registre causa, impacto, duração, correção e eventual ação preventiva. Revise alarmes falsos e alarmes ausentes. Em produção, mudanças de retenção, formato, IAM e tracing devem seguir processo de mudança e plano de reversão. Não reduza retenção para esconder incidentes; faça exportação somente conforme controles institucionais.

## 18.24 Checklist

- [x] Logging JSON e nível apropriado configurados na Lambda.
- [x] Execution role grava apenas nos grupos necessários.
- [x] Retenção e acesso aos logs definidos por ambiente.
- [x] API Gateway REST access logs incluem request ID e omitem dados sensíveis.
- [x] Role de CloudWatch Logs do API Gateway configurada na região.
- [x] Métricas API/Lambda/DynamoDB e dimensões confirmadas.
- [x] Alarmes de erro, throttling e latência ligados a destino SNS testado.
- [x] X-Ray habilitado conforme necessidade, com permissions e amostragem compreendidas.
- [x] Aplicação não registra tokens, corpo completo ou claims completas.
- [x] `userId` de negócio vem apenas de claim `sub` validada; ownership é verificada na Lambda.
- [x] Postman valida cenários sem transformar console local em monitoramento de produção.
- [x] Testes incluem isolamento entre usuários e conversão Decimal.
- [x] Python 3.12 e demais runtimes foram conferidos na lista atualmente suportada.

## 18.25 Referências oficiais

[1] "Logging e monitoramento de Lambda Python"
<br>https://docs.aws.amazon.com/lambda/latest/dg/python-logging.html
<br>

[2] "Controles avançados de logs da Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/monitoring-logs.html
<br>

[3] "Rastreamento de funções Lambda com X-Ray"
<br>https://docs.aws.amazon.com/lambda/latest/dg/services-xray.html
<br>

[4] "Instrumentação Python para X-Ray"
<br>https://docs.aws.amazon.com/lambda/latest/dg/python-tracing.html
<br>

[5] "Métricas CloudWatch para API Gateway REST"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/monitoring-cloudwatch.html
<br>

[6] "Métricas e dimensões do API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-metrics-and-dimensions.html
<br>

[7] "X-Ray para API Gateway REST"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-xray.html
<br>

[8] "Configurar logging de API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-logging.html
<br>

[9] "Métricas CloudWatch do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Monitoring-metrics-with-Amazon-CloudWatch.html
<br>

[10] "Métricas e dimensões do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/metrics-dimensions.html
<br>

[11] "Cognito User Pools como autorizador de REST API"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

[12] "Runtimes suportados pela AWS Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

[13] "Depuração de requisições com Postman Console"
<br>https://learning.postman.com/docs/sending-requests/response-data/troubleshooting-api-requests/
<br>

[14] "Análise de logs com CloudWatch Logs Insights"
<br>https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AnalyzingLogData.html
<br>

## 18.26 Conclusão

Com logs estruturados, métricas padrão, alarmes acionáveis e tracing amostrado, a equipe consegue localizar falhas e lentidão na API `records` sem confundir observabilidade com autorização. Comece no laboratório, valide permissões, dimensões e notificações, e promova configurações para produção com limiares, retenção, mascaramento e acesso aprovados. A conversão explícita de `Decimal`, a proteção de tokens e o uso exclusivo da claim `sub` para identidade continuam sendo responsabilidades da implementação da Lambda.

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
