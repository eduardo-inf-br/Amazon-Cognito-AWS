# Capítulo 20 — Administração, manutenção e operação

## 1. Título

**Administração, manutenção e operação** de uma API REST serverless na AWS com Amazon Cognito User Pool, API Gateway REST API, AWS Lambda em Python, Amazon DynamoDB e Postman.

Este capítulo é operacional e independente: descreve como administrar os componentes e usuários, proteger permissões, rotacionar segredos quando existirem, recuperar dados, responder a incidentes, atualizar a solução e controlar custos. Os comandos são direcionados a `us-east-1`, com placeholders explícitos; adapte-os somente após confirmar conta, região, nomes e janela de mudança.

## 2. Objetivos

Ao final, a equipe deverá conseguir:

- executar rotinas de saúde, mudanças e manutenção com trilha de auditoria;
- administrar usuários do Cognito e permissões AWS sem confundir autenticação com autorização de negócio;
- ativar e testar recuperação de `Records` por PITR e backup sob demanda;
- diagnosticar falhas em `/records` e `/records/{id}` por evidência em API Gateway, Lambda e DynamoDB;
- planejar atualizações da Lambda, dependências, runtime e configuração sem alterar produção às cegas;
- observar consumo, capacidade e custos e validar medidas de otimização.

## 3. Pré-requisitos

Tenha AWS CLI v2 instalada, atualizada e configurada com perfil autenticado por IAM Identity Center, função federada ou outro mecanismo aprovado. Não use credenciais de longo prazo em scripts ou neste documento. O operador precisa das permissões mínimas para as tarefas executadas, por exemplo leitura de configuração/logs para diagnóstico e permissões específicas de backup/restore ou atualização para mudanças.

Confirme a conta e a região antes de qualquer comando mutável:

```bash
aws sts get-caller-identity --profile <PERFIL_AWS>
aws configure get region --profile <PERFIL_AWS>
```

Resultado esperado: identidade da conta autorizada e região `us-east-1` ou a região explicitamente aprovada. Pare se a conta ou região não corresponder ao ambiente pretendido. Configure variáveis locais sem segredos:

```bash
export AWS_PROFILE='<PERFIL_AWS>'
export AWS_REGION='us-east-1'
export TABLE_NAME='Records'
export FUNCTION_NAME='RecordsApiFunction'
```

Requisitos adicionais: acesso controlado ao AWS Management Console, runbooks internos, alertas, inventário de recursos, política de retenção e responsáveis de plantão. Em Postman, use uma coleção e ambientes separados para laboratório, homologação e produção; mantenha tokens fora de arquivos exportados e do controle de versão.

## 4. Introdução

Uma arquitetura serverless continua exigindo operação: mudanças de autorização, limites de serviço, erros de código, excesso de chamadas, expiração de tokens, dados excluídos por engano e custos precisam de responsáveis e procedimentos testados. Não trate o uso de serviços gerenciados como substituto para monitoramento, backup, testes de recuperação e gestão de acessos.

Este capítulo usa exclusivamente o exemplo `records`: tabela `Records`, partition key string `userId`, sort key string `itemId`, e rotas `GET/POST /records` e `GET/PUT/DELETE /records/{id}` conforme implementadas no projeto. `status-index` é um GSI opcional. O capítulo não presume que endpoints administrativos estejam expostos pela API.

## 5. Conceitos

**Autenticação** confirma a identidade no Cognito; **autorização de método** controla a entrada na API; **autorização de negócio** decide se a pessoa pode acessar um item. Na API Gateway **REST API**, o autorizador tradicional Cognito User Pools é do tipo `COGNITO_USER_POOLS`, não o JWT authorizer de HTTP API. Sem authorization scopes configurados no método, o autorizador usa ID token; com scopes OAuth configurados, usa access token para avaliar os scopes. Não misture essa configuração com o comportamento de HTTP API JWT authorizer. [1]

A autorização de ownership deve ocorrer também na Lambda. Em integração proxy REST, as claims ficam em `event.requestContext.authorizer.claims`; derive `userId` exclusivamente de `sub` validado pelo authorizer. Nunca aceite `userId` do corpo, query string ou caminho como identidade. A chave usada na consulta deve combinar o `sub` com o `itemId` solicitado. [2]

PITR mantém pontos de recuperação contínuos dentro de uma janela configurável de 1 a 35 dias; restaurar cria uma nova tabela, não substitui automaticamente a tabela ativa. Mudanças de segredo só são rotação quando o valor é atualizado tanto no Secrets Manager quanto no serviço externo que o valida. [3] [4]

## 6. Arquitetura operacional

```mermaid
flowchart LR
  U[Cliente / Postman] -->|ID token ou access token conforme scopes| G[API Gateway REST API]
  G -->|Cognito User Pools authorizer| C[Cognito User Pool]
  G -->|Lambda proxy event| L[RecordsApiFunction]
  L -->|sub da claim validada; ownership| D[(DynamoDB Records\nPK userId / SK itemId)]
  L --> CW[CloudWatch Logs e métricas]
  G --> AG[API Gateway métricas e logs]
  D --> B[PITR / backup sob demanda]
  O[Operador com IAM mínimo] --> C
  O --> G
  O --> L
  O --> D
```

A API Gateway valida o token e entrega contexto de autorização à Lambda. A função valida a rota e o payload, extrai `sub`, impõe ownership e acessa a tabela pelo papel de execução IAM. O operador administra recursos pelo plano de controle AWS, nunca usando credencial administrativa de usuário final dentro da aplicação.

## 7. Componentes administrados

- **Cognito User Pool**: ciclo de vida de contas, estado de usuários, grupos e configuração de clientes. Client ID e User Pool ID não são senhas, mas devem ser documentados como identificadores de ambiente. Um client secret não deve ser distribuído a clientes públicos, como aplicativos móveis ou Postman.
- **API Gateway REST API**: recursos/métodos, authorizer, integração Lambda, estágios, implantação, logs e métricas. Alterações de método não passam a valer no estágio até nova implantação, quando aplicável.
- **`RecordsApiFunction`**: código, runtime, handler, variáveis, timeout, memória, papel IAM, concorrência e logs. Atualize por pipeline versionado; em produção prefira publicar versão e promover alias conforme a estratégia implantada.
- **DynamoDB `Records`**: chaves `userId` (string, partition key) e `itemId` (string, sort key); capacidade, índices, criptografia, PITR e backups. `status-index` é opcional e só deve existir se consulta e modelo de escrita exigirem.
- **Postman**: coleção de testes e ambientes. Não é fonte de verdade de produção nem cofre de credenciais da AWS.

## 8. Requisitos operacionais

Defina antes de produção: proprietários e substitutos, severidade e escalonamento, RTO (tempo-alvo de recuperação) e RPO (perda de dados aceitável), retenção de logs e backups, janelas de mudança, aprovação de deploy, plano de reversão e critérios de sucesso. O serviço não define automaticamente esses objetivos.

Use ambientes independentes e nomes/IDs inequívocos. Laboratório deve conter dados fictícios e permissões restritas. Produção exige revisão por pares, mudança aprovada, teste de regressão, plano de reversão e evidência de execução. Habilitar PITR e criar backups podem gerar cobrança; verificar preços e estimativas na região antes de ativar recursos.

## 9. Preparação operacional

Faça inventário de IDs e parâmetros por ambiente: `<AWS_ACCOUNT_ID>`, `<REST_API_ID>`, `<API_STAGE>`, `<USER_POOL_ID>`, `<LAMBDA_ROLE_ARN>`, tabela e região. Não grave valores de token, senha ou chave privada no inventário.

Antes da janela, abra change record com motivo, aprovador, comandos a executar, recursos envolvidos, saída esperada, validação, critério de abortar e reversão. Em produção, use perfil federado e session curta, confirme `aws sts get-caller-identity`, e execute primeiro consultas de leitura. Capture request IDs e horários em UTC para incidentes, removendo dados pessoais desnecessários.

## 10. Instalação e ciclo de atualização

A instalação inicial da infraestrutura não é refeita por este capítulo. Para atualização de código, compile/teste no pipeline existente, gere pacote imutável e registre hash/build. Não atualize arquivos manualmente no console sem rastrear a mudança no repositório e no pipeline.

Runtime Python 3.12 é um alvo possível, mas não deve ser tratado como garantia permanente: antes de deploy verifique a lista de runtimes suportados e datas de descontinuação da AWS, e confirme que o runtime ainda aceita criação/atualização em `us-east-1`. No momento consultado, a tabela oficial listava `python3.12` para Lambda com data projetada de depreciação em 31 de outubro de 2028; datas projetadas estão sujeitas a mudança. Revalide na data da mudança. [5]

Roteiro: (1) atualizar dependências fixadas e revisar avisos de segurança; (2) executar testes unitários, integração e segurança; (3) publicar em laboratório; (4) executar Postman e teste de carga proporcional; (5) implantar em homologação; (6) promover produção com aprovação e observabilidade; (7) verificar métricas, erros e latência; (8) reverter se os critérios acordados forem ultrapassados. Alterações de tabela, chaves ou formato de item requerem plano de migração e compatibilidade retroativa, não apenas deploy de função.

## 11. Configuração operacional

A Lambda deve receber parâmetros não secretos em configuração, como nome de tabela. Prefira papel IAM com permissões restritas a ações e recursos necessários, por exemplo leituras/escritas limitadas à tabela e índices usados. Não conceda `dynamodb:*` ou acesso administrativo amplo sem justificativa documentada.

Configure alarmes e painéis para ao menos erros e duração da Lambda, throttles, concorrência, invocações, erros/throttles de API Gateway e métricas de consumo/limitação da tabela. Escolha limiares a partir de linha de base e SLOs; não copie limiares genéricos sem testar. Configure retenção de CloudWatch Logs conforme política de segurança e custo. Logs não devem conter bearer tokens, senhas, corpos completos com dados pessoais ou claims além do estritamente necessário.

## 12. Parametrização por ambiente

Use parâmetros explícitos, sem defaults silenciosos entre ambientes. No Postman, use variáveis `baseUrl`, `accessToken` ou `idToken` conforme método configurado, `recordId` e dados de teste. Marque valores sensíveis como sensíveis e prefira Postman Vault para segredos; mascaramento visual não equivale a segredo criptográfico e valores compartilhados podem ser vistos por colaboradores. Tokens são temporários: obtenha-os por fluxo aprovado, não os cole em documentação. [6]

Exemplo conceitual de ambiente Postman (não importar como valores reais):

```json
{
  "name": "records-lab",
  "values": [
    {"key": "baseUrl", "value": "https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>", "enabled": true},
    {"key": "recordId", "value": "<ITEM_ID_DE_TESTE>", "enabled": true},
    {"key": "token", "value": "<TOKEN_TEMPORARIO_NAO_COMMITAR>", "enabled": true, "type": "secret"}
  ]
}
```

A forma de exportação e os recursos de segredo variam por versão e configuração do Postman. Revise exportações antes de compartilhá-las; remova tokens locais e variáveis sensíveis.

## 13. Exemplos de administração

**Suspender usuário comprometido:** localizar o usuário pelo identificador conhecido no User Pool correto, confirmar ambiente e aprovar o bloqueio; depois revogar sessões/tokens de acordo com o procedimento de resposta a incidente. Desabilitar usuário não deve ser confundido com apagar dados em `Records`. O efeito sobre tokens já emitidos e sobre chamadas em curso deve ser validado na configuração e documentação Cognito.

**Acesso negado a item:** confirme no evento de teste que `sub` vem do contexto do authorizer; confira a chave consultada `userId=sub` e `itemId=<id>`. Um item pertencente a outro `sub` deve resultar em resposta que não revele conteúdo. Não “corrija” adicionando `userId` à request.

**Restauração:** restaurar PITR para `Records-recovery-<DATA>` (nome placeholder), comparar dados e índices, apontar uma versão de homologação para a tabela restaurada e executar testes antes de qualquer troca de produção.

## 14. CLI AWS completo quando pertinente

Os comandos abaixo usam AWS CLI v2 e placeholders destacados por `<...>`. Substitua-os por valores válidos, removendo os sinais `< >`. O operador precisa das permissões IAM correspondentes. Comece por comandos de leitura e confirme conta/região. `--profile` escolhe as credenciais nomeadas; `--region` fixa a região; `--output json` facilita inspeção. Não cole tokens ou senhas em argumentos de shell.

**Inspecionar tabela e função:**

```bash
aws dynamodb describe-table --table-name Records --region us-east-1 --profile <PERFIL_AWS> --output json
aws lambda get-function-configuration --function-name RecordsApiFunction --region us-east-1 --profile <PERFIL_AWS> --output json
```

Resultado esperado: schema com `userId` HASH e `itemId` RANGE, índices conforme inventário e configuração da função coerente. `ResourceNotFoundException` geralmente indica conta/região/nome incorreto ou falta de permissão; confirme identidade antes de repetir.

**Ativar PITR:**

```bash
aws dynamodb update-continuous-backups \
  --table-name Records \
  --point-in-time-recovery-specification PointInTimeRecoveryEnabled=true,RecoveryPeriodInDays=35 \
  --region us-east-1 --profile <PERFIL_AWS>
```

`RecoveryPeriodInDays=35` solicita a janela máxima documentada; reduza conforme política, ciente de que encurtar a janela não reduz o preço PITR conforme a documentação atual. A ativação pode não produzir imediatamente o primeiro ponto restaurável. Consulte o estado:

```bash
aws dynamodb describe-continuous-backups --table-name Records --region us-east-1 --profile <PERFIL_AWS> --output json
```

Valide `PointInTimeRecoveryStatus` como habilitado e anote `LatestRestorableDateTime`. Se a especificação for rejeitada, valide versão/forma do CLI e parâmetros permitidos; se negada, solicite a permissão específica ao administrador, não privilégios amplos.

**Backup sob demanda nomeado:**

```bash
aws dynamodb create-backup \
  --table-name Records \
  --backup-name Records-predeploy-<AAAAMMDD-HHMM-UTC> \
  --region us-east-1 --profile <PERFIL_AWS>
```

Guarde o `BackupArn` retornado e confirme o estado pelo console/`describe-backup`. Nome único é necessário. Um backup bem-sucedido não prova que a restauração foi ensaiada. Considere retenção, cópia entre contas/regiões e custos da política da organização.

**Restaurar PITR para nova tabela:**

```bash
aws dynamodb restore-table-to-point-in-time \
  --source-table-name Records \
  --target-table-name Records-recovery-<AAAAMMDD> \
  --restore-date-time '<UTC_ISO8601_ANTERIOR_AO_HORARIO_ATUAL>' \
  --region us-east-1 --profile <PERFIL_AWS>
```

Exemplo apenas de formato de data: `2026-12-01T10:15:00Z`; escolha data dentro da janela realmente restaurável indicada por `describe-continuous-backups`. Alternativamente, omita `--restore-date-time` para restauração mais recente disponível conforme a API/CLI. A restauração cria uma nova tabela; aguarde a tabela ficar `ACTIVE`, verifique chaves, índices, configurações e dados. Não altere alias/configuração de produção até validar e aprovar. Para backup sob demanda, o comando de restauração é `aws dynamodb restore-table-from-backup --target-table-name <NOVA_TABELA> --backup-arn <BACKUP_ARN> --region us-east-1 --profile <PERFIL_AWS>`.

**Administrar usuário Cognito:**

```bash
aws cognito-idp list-users --user-pool-id <USER_POOL_ID> --region us-east-1 --profile <PERFIL_AWS> --limit 20
aws cognito-idp admin-disable-user --user-pool-id <USER_POOL_ID> --username '<USUARIO_EXATO>' --region us-east-1 --profile <PERFIL_AWS>
aws cognito-idp admin-enable-user --user-pool-id <USER_POOL_ID> --username '<USUARIO_EXATO>' --region us-east-1 --profile <PERFIL_AWS>
```

`list-users` pode retornar atributos pessoais: restrinja a saída e não a anexe a tickets abertos. Disable/enable são operações administrativas auditáveis e mutáveis; exija autorização, confirmação do User Pool e registro de motivo. Não use `--username` com valores fornecidos sem validação por usuário final. Para revogação de tokens/sessões, avalie `admin-user-global-sign-out` de acordo com procedimento e impacto.

**Ver logs recentes da função:**

```bash
aws logs tail /aws/lambda/RecordsApiFunction --since 30m --follow --region us-east-1 --profile <PERFIL_AWS>
```

Interrompa `--follow` com Ctrl+C; logs podem conter dados sensíveis se a aplicação estiver mal instrumentada. Se o log group não existir, verifique se a função já foi invocada e permissões de Logs.

**Atualização de código em laboratório apenas:**

```bash
aws lambda update-function-code \
  --function-name RecordsApiFunction \
  --zip-file fileb://<CAMINHO_DO_PACOTE_TESTADO>.zip \
  --region us-east-1 --profile <PERFIL_AWS>
aws lambda wait function-updated-v2 --function-name RecordsApiFunction --region us-east-1 --profile <PERFIL_AWS>
aws lambda get-function-configuration --function-name RecordsApiFunction --region us-east-1 --profile <PERFIL_AWS> --query '{State:State,LastUpdateStatus:LastUpdateStatus,Runtime:Runtime,Version:Version}'
```

O pacote deve conter handler/dependências no layout correto. Aguarde a atualização, invoque testes e confira `LastUpdateStatus`. Este comando altera código e não publica automaticamente estratégia completa de versão/alias ou deploy API Gateway; use pipeline aprovado em produção. Em erro de pacote, valide URI, permissões, compatibilidade de arquitetura e dependências. Em erro de runtime, revalide suporte vigente.

## 15. Código comentado pertinente

O exemplo abaixo ilustra uma salvaguarda essencial, não uma API completa. `claims` deve vir do evento proxy REST do API Gateway, após validação pelo Cognito User Pools authorizer. O parâmetro `item_id` deve vir da rota. Em produção, converta exceções em respostas padronizadas e aplique validação de entrada e logs sem dados sensíveis.

```python
from decimal import Decimal
import json
import boto3

# Reutiliza o cliente fora do handler; o nome da tabela é parâmetro, não segredo.
ddb = boto3.resource("dynamodb", region_name="us-east-1")

def json_safe(value):
    """Converte Decimal do DynamoDB para tipos JSON; adapte precisão conforme o domínio."""
    if isinstance(value, Decimal):
        # IDs/contagens inteiras permanecem inteiros; frações tornam-se float,
        # alternativa inadequada se o domínio exigir precisão decimal exata.
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    return value

def get_owned_record(event, item_id, table_name):
    claims = (event.get("requestContext", {})
                   .get("authorizer", {})
                   .get("claims", {}))
    user_id = claims.get("sub")
    if not user_id:
        raise PermissionError("Claim sub ausente; não aceitar identidade do request")

    # Ownership é parte da chave consultada. Não buscar por itemId isoladamente
    # e depois confiar em userId enviado pelo cliente.
    response = ddb.Table(table_name).get_item(
        Key={"userId": user_id, "itemId": item_id},
        ConsistentRead=True,
    )
    item = response.get("Item")
    if item is None:
        return None
    return json_safe(item)

# Exemplo de serialização para resposta proxy:
# body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
```

A função deve negar chamadas sem claim e não deve aceitar `userId` do corpo ou query string como alternativa. A conversão para `float` pode perder precisão; para moeda ou decimais exatos, defina serialização deliberada (por exemplo, string decimal) e contrato JSON compatível com clientes. A operação `GetItem` por chave composta atende o esquema definido; índices e consultas adicionais exigem desenho específico.

## 16. Console AWS

No console, selecione explicitamente `us-east-1` e valide a conta. Em DynamoDB, abra `Tables > Records` para conferir chaves, índices, capacidade, PITR e backups. Em Lambda, abra `RecordsApiFunction` para estado, runtime, memória, timeout, variáveis, papel de execução, versões e métricas. Em API Gateway, confira a REST API, estágio implantado, configuração do Cognito User Pools authorizer e métodos protegidos. Em Cognito, confira User Pool, usuários e grupos com menor exposição possível.

Rótulos e navegação do console podem mudar. Para uma alteração, capture estado anterior, aplique uma modificação por vez, salve/deploy quando necessário e faça teste funcional. Não altere diretamente em produção sem processo de mudança. Console não substitui auditoria: consulte CloudTrail conforme política para identificar autor e horário de ações de plano de controle.

## 17. Integrações de operação

Use CloudWatch para logs, métricas, dashboards e alarmes; CloudTrail para trilha de ações administrativas; Cost Explorer/Budgets para gasto; pipeline CI/CD para alterações; Postman para regressão funcional. Alertas devem ter proprietário e instrução de resposta, não apenas notificação. Evite que o Postman use chaves IAM de longa duração para chamar a API ou administrar AWS; para a API, use fluxo Cognito e token apropriado.

Segredos de terceiros, quando a aplicação realmente depender deles, podem ser armazenados no AWS Secrets Manager. Rotação automática pode usar mecanismo gerenciado ou função Lambda, dependendo do tipo de segredo; a rotação precisa atualizar o serviço de destino e ser testada antes de produção. A arquitetura descrita não exige segredo de aplicação para o acesso DynamoDB via papel IAM. Não invente nem crie um segredo apenas para preencher esta seção. [4]

## 18. Segurança e administração de permissões

Aplique menor privilégio e separação de funções: administradores de Cognito não precisam automaticamente de permissões para editar dados; deployers não precisam listar usuários; função Lambda não precisa de permissões administrativas de Cognito. Restrinja papel Lambda a ações e recursos necessários, incluindo tabela/índices efetivamente usados. Use IAM Identity Center/federação e MFA conforme política organizacional; não compartilhe usuários ou access keys.

No Cognito, remova ou desabilite acesso conforme política de identidade; documente grupos e uso de scopes. Um scope OAuth pode autorizar o método, mas não substitui ownership do registro. Proteja logs, backups e exports com controles de acesso e retenção. Não registre Authorization header, ID/access token, senha, conteúdo completo de registros ou PII desnecessária. Em incidentes de segredo, revogue/roteie no sistema de destino e confirme consumidores; simplesmente trocar o valor no Secrets Manager pode interromper serviço se a credencial de destino não for atualizada.

## 19. Testes operacionais

Mantenha testes Postman para: sem token (401/403 conforme configuração), token inválido, token válido, criação e leitura do próprio registro, tentativa de leitura/alteração de item de outro usuário, item inexistente, corpo inválido, payload acima do limite definido, throttling e resposta de erro. Não codifique um status esperado sem conferir comportamento configurado da API. Os testes cross-user devem usar duas identidades controladas em laboratório e dados fictícios.

Teste de carga só em ambiente aprovado, com limites de taxa, janela e dados definidos. Monitore throttles da API/Lambda, duração, consumo de DynamoDB e erros enquanto executa. Teste restauração periodicamente em tabela isolada. Teste reversão de deploy e verifique que credenciais/tokens não aparecem no console Postman, relatórios ou logs compartilhados.

## 20. Validação pós-mudança

Após deploy, confirme status de atualização da função, runtime, versão e configuração esperada. Faça chamadas autenticadas a `/records` e `/records/<ITEM_ID_DE_TESTE>` no estágio certo. Verifique resposta, ownership, logs, métricas, alarmes e ausência de aumento anormal de erros/latência. Confirme que API Gateway está apontando para a versão/integracão esperada e que a implantação do estágio foi concluída.

Após ativar PITR, confirme estado habilitado e ponto restaurável. Após restore, aguarde estado ativo, confira schema e índices, faça amostragem controlada e execute a suíte funcional contra a tabela restaurada. Registre responsável, horário, resultado e evidências sem incluir tokens ou dados pessoais.

## 21. Troubleshooting

| Sintoma | Verificações e correções |
|---|---|
| 401/403 | Confirme stage/base URL, User Pool do ambiente, validade/uso do token, header `Authorization` e configuração de authorization scopes. Em REST API sem scopes, teste com ID token; com scopes, use access token com scopes correspondentes. Não confundir com HTTP API JWT authorizer. |
| Lambda recebe `claims` ausente | Confirme método com authorizer Cognito User Pools habilitado, integração proxy e deploy do estágio. O formato pode variar por autorização; para o cenário definido use `event.requestContext.authorizer.claims`. Falhe fechado se `sub` não existir. |
| 404 para item | Verifique `itemId`, `userId` derivado de `sub`, ambiente e rota. Não revele se um item existe para outro usuário; resposta indistinguível pode ser decisão de segurança. |
| 500 / erro de integração | Correlacione horário e request ID com logs da Lambda e execução da API Gateway. Confira formato de resposta proxy, exceções, permissão `dynamodb:GetItem/PutItem/UpdateItem/DeleteItem` conforme rota, tabela e região. |
| `AccessDeniedException` DynamoDB | Inspecione papel de execução e ARN de tabela/índice; solicite permissão mínima necessária. Não resolva com `dynamodb:*`. |
| `ResourceNotFoundException` | Confirme conta, `us-east-1`, nome exato e ambiente. Verifique se restore terminou e tabela está `ACTIVE`. |
| `Decimal is not JSON serializable` | Converter `Decimal` de maneira explícita antes de `json.dumps`; escolher representação que preserve precisão do domínio. |
| Throttling | Correlacione API Gateway, concorrência Lambda e capacidade/limites DynamoDB. Reduza tráfego de teste, use backoff com jitter para clientes apropriados, ajuste capacidade após evidência; não aumente limites sem análise. |
| Token aparentemente válido mas negado | Verifique issuer/User Pool e tipo de token, expiração, scopes exigidos e relógio do cliente. Não copie token de outro ambiente. |
| Logs vazios | Confirme invocação, região, nome do log group e permissões de leitura; primeira invocação pode criar o grupo. |
| PITR sem horário desejado | Compare o horário pedido a `EarliestRestorableDateTime` e `LatestRestorableDateTime`; PITR só restaura dentro da janela disponível. PITR recém reativado pode ter histórico limitado. |
| Postman envia token errado | Inspecione configuração de Authorization herdada da coleção/request e variável ativa do ambiente. Limpe token local após uso; nunca imprima token no Postman Console. |

## 22. Boas práticas

Mantenha código, infraestrutura, políticas IAM e testes sob revisão e controle de versão. Prefira mudança pequena e reversível. Use timeouts coerentes, retries com backoff/jitter somente para falhas transitórias, idempotência onde houver repetição e limites adequados para proteger dependências. Reutilize clientes SDK fora do handler, mas não mantenha estado de usuário entre invocações. A AWS recomenda logs estruturados, alarmes baseados em métricas, testes de memória/timeout e IAM restrito. [7]

Faça revisões periódicas de usuários ativos, grupos, papéis IAM, tokens de teste, variáveis e segredos. Elimine ambientes e recursos não usados conforme política; confirme que não são necessários antes de remover. Não use `Scan` recorrente para endpoints de produção se consulta por chave ou índice puder resolver o caso. GSI `status-index` é opcional: monitore utilização, projeção e custo antes de adicioná-lo.

## 23. Operação, continuidade e manutenção preventiva

**Por deploy/diariamente conforme criticidade:** revisar alarmes, erros, throttles, duração, falhas de autorização e mudanças de custo fora do padrão; confirmar que alertas têm responsável. **Semanalmente:** revisar tickets repetidos, tendências e dependências vulneráveis; limpar tokens de teste e investigar falhas de integração. **Mensalmente ou conforme política:** revisar usuários/grupos e permissões privilegiadas, alarmes, orçamento, retenção, versões/runtime e documentação; confirmar PITR habilitado. **Periodicamente e após mudanças importantes:** executar exercício de restauração e reversão, atualizar RTO/RPO e validar contatos de incidente. Frequências são recomendação operacional a ajustar ao risco, não obrigação definida pela AWS.

Plano de continuidade: declarar incidente e responsável; conter credencial comprometida ou tráfego abusivo; determinar impacto e ponto de recuperação; preservar trilhas; restaurar tabela para nome novo; validar integridade/ownership; decidir cutover por procedimento aprovado; observar pós-recuperação; registrar lições. Uma restauração DynamoDB não restaura automaticamente Cognito, configuração API Gateway, código Lambda, variáveis, permissões IAM, segredos ou integrações: esses componentes precisam de recuperação independente por IaC, pipeline e backups apropriados. O PITR restaura em tabela independente; planeje explicitamente troca de configuração e reconciliação de escritas ocorridas após o ponto restaurado. [3] [8]

Para segredos: inventarie consumidor, proprietário, janela, procedimento de rotação, teste e reversão; monitore falhas de autenticação do serviço externo. Rotação deve ocorrer antes da expiração ou após suspeita de comprometimento, seguindo política. Não rotacione client secret Cognito sem avaliar todos os clientes dependentes e plano de transição.

## 24. Checklist de operação

- [x] Conta, região, perfil e ambiente confirmados antes de comandos mutáveis.
- [x] Donos, aprovação, janela, reversão e critérios de abortar registrados.
- [x] Runtime Lambda e dependências verificados na documentação vigente.
- [x] API REST Cognito authorizer e tipo de token/scope conferidos.
- [x] Ownership deriva apenas de `sub`; testes cross-user passam.
- [x] Papel da Lambda segue menor privilégio; sem credenciais AWS embutidas.
- [x] Logs não expõem tokens, credenciais ou dados pessoais indevidos.
- [x] Alarmes e painel cobrem erros, latência/duração, throttles e capacidade.
- [x] PITR e política de backups estão documentados; ponto restaurável validado.
- [x] Restore e reversão exercitados em ambiente isolado dentro da cadência definida.
- [x] Postman separa ambientes e não compartilha tokens/secrets em exportações.
- [x] Custos e uso revistos; recursos opcionais têm justificativa e proprietário.
- [x] Runbook registra resultado, request IDs e mudanças sem anexar segredos.

## 25. Referências oficiais

[1] "Controlar acesso a REST APIs com Cognito User Pools"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

[2] "Integrações proxy Lambda no API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

[3] "Recuperação point-in-time do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html
<br>

[4] "Rotacionar segredos no Secrets Manager"
<br>https://docs.aws.amazon.com/secretsmanager/latest/userguide/rotating-secrets.html
<br>

[5] "Runtimes do Lambda e ciclo de suporte"
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

[6] "Variáveis e dados sensíveis no Postman"
<br>https://learning.postman.com/docs/sending-requests/variables/variables/
<br>

[7] "Boas práticas para funções Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/best-practices.html
<br>

[8] "Backup e restauração do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Backup-Restore.html
<br>

[9] "Otimização de custos para aplicações serverless"
<br>https://docs.aws.amazon.com/wellarchitected/latest/serverless-applications-lens/cost-optimization.html
<br>

[10] "Restaurar uma tabela DynamoDB a um ponto no tempo"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/PointInTimeRecovery.Tutorial.html
<br>

[11] "Monitorar métricas do Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/monitoring-metrics.html
<br>

[12] "Monitorar API Gateway com CloudWatch"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/monitoring-cloudwatch.html
<br>

[13] "Autorização de requisições no Postman"
<br>https://learning.postman.com/docs/sending-requests/authorization/authorization/
<br>

[14] "Preços e cobrança do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Costs.html
<br>

## 26. Conclusão

Operar `Records` com segurança depende de controles complementares: o Cognito autentica, o autorizador protege o método e a Lambda impõe ownership a partir de `sub`; IAM limita o acesso entre serviços; monitoramento e testes revelam degradação; PITR e backups só são úteis quando a restauração foi ensaiada. Em produção, valide conta, região, permissões, custos e suporte vigente antes de cada mudança e mantenha um procedimento auditável de reversão e continuidade.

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
