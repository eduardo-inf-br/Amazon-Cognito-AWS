# 02 — Preparação e configuração do ambiente AWS

## 1. Título

**Capítulo 02 — Preparação e configuração do ambiente AWS**

Este capítulo prepara conta e estação de trabalho para implementar uma API REST Serverless chamada `records`, integrada a Amazon Cognito, API Gateway REST, AWS Lambda em Python e Amazon DynamoDB, com Postman como cliente de testes. O exemplo mantém a convenção do manual: tabela `Records`, chave de partição string `userId`, chave de ordenação string `itemId`, GSI opcional `status-index`, função `RecordsApiFunction` e rotas `/records` e `/records/{id}`.

## 2. Objetivos

Ao concluir, você deverá ter identificado uma conta e região AWS apropriadas; protegido o usuário raiz; escolhido acesso humano por IAM Identity Center ou, quando indisponível, uma alternativa segura; instalado e validado AWS CLI v2; configurado um perfil sem publicar credenciais; preparado conectividade, ferramentas e Postman; e documentado os parâmetros que serão usados nos capítulos de construção.

O capítulo não implanta a API completa nem cria o User Pool, função ou API Gateway. Essas etapas pertencem aos capítulos de implementação. O comando de criação de tabela é um exemplo opcional para laboratório; confirme que a região e a conta estão corretas antes de executá-lo.

## 3. Pré-requisitos

Você precisa de uma conta AWS autorizada para desenvolvimento e de permissão explícita para usar os serviços e recursos indicados. Em uma organização, solicite ao administrador uma conta de laboratório/desenvolvimento e um conjunto de permissões IAM Identity Center com privilégio mínimo. Não use credenciais raiz para tarefas diárias.

Na estação de trabalho, use uma versão atualizada de Windows, macOS ou Linux suportada pela AWS CLI v2. Tenha terminal, acesso à internet HTTPS, navegador para autenticação SSO e espaço para instalar AWS CLI v2, Python local se for validar código, Git opcional e Postman. A AWS atualiza seus requisitos e versões; consulte a página oficial de instalação antes de instalar.

Use placeholders conspícuos, nunca valores reais em exemplos, documentação ou repositórios: `<AWS_ACCOUNT_ID>`, `<SSO_START_URL>`, `<USER_POOL_ID>`, `<CLIENT_ID>`, `<API_ID>`, `<AWS_REGION>` e `<API_BASE_URL>`. A região definida para os exemplos deste manual é `us-east-1`; altere-a conscientemente se o ambiente escolhido exigir outra.

## 4. Introdução

A preparação segura é parte da implementação. Credenciais locais controlam recursos da conta; a role de execução da Lambda controla acesso do código à tabela; e o Cognito autentica pessoas que chamam a API. São identidades diferentes e não devem ser confundidas. Uma pessoa autenticada no Cognito não recebe automaticamente permissões IAM, e a role de Lambda não deve ser compartilhada com Postman.

O laboratório deve usar conta isolada, dados sintéticos e recursos identificados como teste. Produção exige governança de acesso, revisão de políticas, monitoramento, gestão de segredos, processo de mudanças, orçamento/alertas e controles organizacionais próprios. Este capítulo dá uma base de preparação, não uma certificação de conformidade nem substitui revisão de segurança.

## 5. Conceitos

**Conta AWS** é o limite administrativo e de faturamento no qual os recursos são criados. **Região** é a localização geográfica lógica do endpoint de serviço; recursos como tabela, função, API REST e User Pool são associados a regiões. Mantenha-os na mesma região neste exemplo, salvo decisão arquitetural documentada.

**Usuário raiz** é a identidade proprietária da conta, com acesso amplo. Proteja-a com senha exclusiva e MFA; use-a somente para tarefas que exijam especificamente raiz. **IAM Identity Center** é o caminho recomendado pela AWS para acesso humano federado com credenciais temporárias. **IAM role** concede permissões assumidas temporariamente. **IAM user** é uma identidade persistente; evite access keys de longa duração para pessoas e workloads.

**Role de desenvolvimento** é assumida por um operador/ferramenta para administrar recursos, sob política restrita. **Role de execução da Lambda** é assumida pelo serviço Lambda e recebe somente ações de dados necessárias em `Records`. Não reutilize uma para a outra.

**Cognito User Pool** autentica usuários da aplicação e emite tokens. No API Gateway **REST API**, o autorizador tradicional é do tipo `COGNITO_USER_POOLS`; ele não é o JWT authorizer do API Gateway HTTP API. Sem authorization scopes configurados no método, o Cognito authorizer REST interpreta o token como ID token para claims de identidade. Com scopes OAuth configurados, valida o access token e os scopes requeridos. Escolha o fluxo deliberadamente. Após validar o token, a Lambda deve impor autorização de negócio e ownership: obtenha `userId` exclusivamente da claim validada `sub`, nunca de campo, query string ou caminho enviado pelo cliente.

Para integração Lambda proxy REST, claims de autorização ficam em `event.requestContext.authorizer.claims`. Não suponha esse formato em HTTP API, cujo evento e mecanismo JWT são diferentes. Em leituras e escritas DynamoDB, a aplicação também deve converter `Decimal` para tipo JSON suportado antes de serializar a resposta.

## 6. Arquitetura

```mermaid
flowchart LR
  Dev[Pessoa desenvolvedora] -->|SSO / credenciais temporárias| CLI[AWS CLI v2]
  Postman -->|Bearer token Cognito| APIGW[API Gateway REST API]
  APIGW -->|COGNITO_USER_POOLS authorizer| Cognito[Cognito User Pool]
  APIGW -->|Lambda proxy| Lambda[RecordsApiFunction]
  Lambda -->|Role de execução, acesso mínimo| DDB[(DynamoDB Records)]
  DDB --- Keys[userId PK string + itemId SK string]
  DDB -. opcional .-> GSI[status-index]
```

A CLI configura e administra recursos com a identidade de desenvolvimento. Postman testa a API autenticando um usuário Cognito. A Lambda acessa DynamoDB usando credenciais temporárias da role de execução fornecidas pelo ambiente Lambda. Não coloque access keys AWS no código Python, nas variáveis do Postman, na função ou no cliente da API.

## 7. Componentes

- Conta AWS de laboratório/desenvolvimento ou conta AWS autorizada pela organização; região de referência `us-east-1`.
- AWS IAM Identity Center para desenvolvedores, se disponível. Caso contrário, use o método corporativo aprovado e de credenciais temporárias; access keys IAM persistentes são exceção, não padrão.
- AWS CLI versão 2, perfil nomeado e ferramentas de terminal.
- Amazon Cognito User Pool; API Gateway **REST API** e autorizador tradicional `COGNITO_USER_POOLS`.
- AWS Lambda `RecordsApiFunction`, runtime Python selecionado dentre os atualmente suportados e uma role de execução dedicada.
- DynamoDB `Records`, chave de partição `userId` (String) e chave de ordenação `itemId` (String); `status-index` é opcional e só deve ser criado se a consulta de negócio exigir.
- Postman para enviar chamadas HTTPS e `Authorization: Bearer <TOKEN>` à API implantada.

## 8. Requisitos

Registre o ID da conta autorizado, região de implantação, pessoa responsável, finalidade e prazo de retenção do laboratório. Confirme limites de serviço, cotas, políticas organizacionais, regras de rede e faturamento aplicáveis. DynamoDB em modo on-demand evita definir capacidade provisionada no exemplo de laboratório, mas ainda pode gerar cobrança; confirme preços vigentes e apague recursos temporários ao terminar.

Para produção, use ambientes e contas separados, controle de mudanças e revisão de IAM. Para laboratório, use dados não sensíveis, orçamento/alertas e uma identidade de desenvolvimento de escopo restrito. O acesso à API pode ser público na camada de transporte e protegido por Cognito; isso não significa que a API deva confiar em dados de identidade fornecidos no corpo da requisição.

## 9. Preparação da conta

1. Entre no console AWS por um portal de acesso autorizado. Confira o nome/alias e ID da conta no console e registre o ID apenas em local aprovado. Não cole o ID em issue pública.
2. Selecione uma conta dedicada a laboratório quando disponível. Verifique com o administrador se há SCPs, permission boundaries, políticas de região ou requisitos de tagging.
3. Escolha uma região onde os serviços necessários estejam disponíveis e aprovada pela organização. Para exemplos, a região é `us-east-1`. O `--region` em comandos evita depender de uma região implícita.
4. Confira custos e defina orçamento/alertas no mecanismo institucional ou AWS Budgets. Alertas de orçamento não necessariamente interrompem recursos ou custos.
5. No console, habilite MFA para a identidade raiz e guarde os métodos de recuperação em local seguro. Não use a raiz para acesso cotidiano e não crie access keys raiz.

A página oficial de boas práticas recomenda proteger o usuário raiz, MFA, credenciais temporárias para humanos/workloads e privilégio mínimo [1]. Para contas organizacionais, siga o procedimento central de identidade da organização.

## 10. Instalação das ferramentas

### AWS CLI v2

Instale pelo instalador oficial do sistema operacional conforme a documentação AWS [2]. Em Linux x86_64, o instalador oficial disponibiliza pacote ZIP; use somente se a arquitetura corresponder. Exemplo para Debian/Ubuntu x86_64:

```bash
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "/tmp/awscliv2.zip"
unzip -q /tmp/awscliv2.zip -d /tmp/awscli-install
sudo /tmp/awscli-install/aws/install
aws --version
```

O comando baixa o instalador oficial, extrai-o e instala a CLI; exige `curl`, `unzip` e `sudo`. A saída deve começar com `aws-cli/2.`. Para ARM, macOS ou Windows, use o instalador correspondente na página oficial, não este endereço x86_64. Se `aws` não for encontrado, verifique PATH e instalação prévia da versão 1 (`which aws`, `aws --version`) e remova conflito seguindo a documentação, sem apagar configurações `.aws` inadvertidamente.

### Outras ferramentas

Instale Python para testes locais somente se necessário; o runtime da Lambda é selecionado separadamente. Instale Postman por canal oficial e use uma versão atual. Opcionalmente instale Git, editor e `jq`. Não instale extensões desconhecidas que solicitem acesso às credenciais AWS.

## 11. Configuração de identidade e acesso

### Caminho recomendado: IAM Identity Center

Peça ao administrador o URL do portal/Start URL, região do IAM Identity Center, conta, permission set apropriado e acesso permitido. Em terminal, execute:

```bash
aws configure sso --profile records-dev
```

Siga os prompts: informe a sessão SSO, `<SSO_START_URL>`, região do diretório SSO, escopo `sso:account:access`, selecione a conta autorizada e um permission set de desenvolvimento de privilégio mínimo, configure região padrão `us-east-1`, saída `json` e perfil `records-dev`. O comando interativo grava metadados de perfil em `~/.aws/config`; credenciais temporárias são obtidas após login. Não coloque segredo no arquivo de configuração.

Autentique e valide:

```bash
aws sso login --profile records-dev
aws sts get-caller-identity --profile records-dev
aws configure get region --profile records-dev
```

O login pode abrir navegador para autenticação. `get-caller-identity` deve retornar o ARN/Account correspondente ao acesso autorizado; confira `Account` com `<AWS_ACCOUNT_ID>`. `configure get region` deve mostrar `us-east-1`. Se a conta/role não aparecer, solicite acesso ao administrador. Se sessão expirar, refaça `aws sso login`.

A AWS CLI moderna recomenda o provedor de token SSO e perfis nomeados [3]. Não copie tokens de sessão para Postman, scripts ou repositório.

### Alternativa controlada

Se IAM Identity Center não estiver disponível, use autenticação temporária ou federação aprovada pela organização. Não crie uma access key humana apenas por conveniência. Se um caso excepcional exigir access key, use usuário IAM dedicado e restrito, MFA quando aplicável, armazenamento seguro, rotação e plano de revogação. Nunca use a identidade raiz nem compartilhe chave entre pessoas. A AWS classifica credenciais de longo prazo como não recomendadas quando credenciais temporárias podem atender [4].

## 12. Parametrização do ambiente

Mantenha um inventário local sem segredos. Exemplo conceitual:

```text
AWS_PROFILE=records-dev
AWS_REGION=us-east-1
DYNAMODB_TABLE=Records
DYNAMODB_PK=userId (String)
DYNAMODB_SK=itemId (String)
DYNAMODB_GSI=status-index (opcional)
LAMBDA_FUNCTION=RecordsApiFunction
COGNITO_USER_POOL_ID=<USER_POOL_ID>
COGNITO_APP_CLIENT_ID=<CLIENT_ID>
API_ID=<API_ID>
API_BASE_URL=<API_BASE_URL>
```

Use `<...>` como indicação de substituição, nunca como valor literal em comando produtivo. IDs e URLs da conta/API são sempre placeholders conspícuos neste manual. Não armazene senha, client secret, access key, secret key, token JWT ou refresh token no inventário, Git, captura de tela ou workspace compartilhado.

Perfis se selecionam com `--profile records-dev` ou `AWS_PROFILE=records-dev`. A região se define com `--region us-east-1` ou configuração equivalente. Declare ambos em comandos críticos para evitar operar no ambiente errado. Inspecione arquivos de configuração apenas para metadados; não imprima segredos em logs.

## 13. Exemplos de comandos de verificação e provisionamento de laboratório

Verificar identidade e configuração antes de qualquer alteração:

```bash
aws sts get-caller-identity --profile records-dev
aws configure list --profile records-dev
aws dynamodb list-tables --profile records-dev --region us-east-1
```

O primeiro confirma a identidade efetiva; o segundo informa origem de configurações; o terceiro lista tabelas na região. Não compartilhe saída sem remover IDs/ARNs conforme a política local.

A criação de tabela abaixo é **opcional**, executável somente em conta/região de laboratório aprovadas. `--billing-mode PAY_PER_REQUEST` configura capacidade on-demand. `--attribute-definitions` define os atributos usados nas chaves, não o esquema de todos os campos. `--key-schema` estabelece PK/SK; `--table-name` identifica a tabela.

```bash
aws dynamodb create-table \
  --table-name Records \
  --attribute-definitions AttributeName=userId,AttributeType=S AttributeName=itemId,AttributeType=S \
  --key-schema AttributeName=userId,KeyType=HASH AttributeName=itemId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST \
  --region us-east-1 \
  --profile records-dev
```

Resultado esperado: descrição da tabela com status inicial `CREATING`. Aguarde e valide:

```bash
aws dynamodb wait table-exists --table-name Records --region us-east-1 --profile records-dev
aws dynamodb describe-table --table-name Records --region us-east-1 --profile records-dev
```

Confirme `TableStatus` `ACTIVE`, PK `userId` do tipo `S` e SK `itemId` do tipo `S`. Se `ResourceInUseException` ocorrer, a tabela já existe; descreva-a em vez de tentar recriar. `AccessDeniedException` indica falta de permissão ou bloqueio organizacional: não amplie permissões sem revisão. `UnrecognizedClientException`/falha de assinatura sugere sessão expirada, credenciais incorretas ou relógio local fora de sincronia; refaça SSO e verifique hora. `ResourceNotFoundException` durante consulta pode indicar nome ou região incorretos.

O índice `status-index` não é criado por esse comando e não é obrigatório. Índice secundário global requer definição de atributos/chaves e projeção apropriadas ao padrão de consulta, além de capacidade/custos próprios. Projete-o somente quando consulta por status for requisito conhecido; não acrescente índices especulativamente.

## 14. AWS CLI completo quando pertinente

O comando mínimo para inspecionar versão e autenticação:

```bash
aws --version
aws sso login --profile records-dev
aws sts get-caller-identity --profile records-dev --region us-east-1
```

As flags `--profile` escolhem a identidade configurada e `--region` fixa o endpoint/região. O SSO fornece credenciais temporárias, não uma chave estática para inserir manualmente. `aws configure list-profiles` lista nomes de perfis sem expor valores secretos. `aws configure list --profile records-dev` mostra de onde vêm as configurações; trate a saída com cautela.

Para ver a configuração geral de perfil SSO, consulte `~/.aws/config` (Linux/macOS) ou `%UserProfile%\.aws\config` (Windows). Com a configuração recomendada, `~/.aws/credentials` pode não ter chave do perfil SSO. Não compartilhe estes arquivos automaticamente: podem conter outros métodos de autenticação e metadados internos. Não execute `aws configure` com `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` em argumentos de shell ou histórico. Não publique credenciais em variáveis do pipeline.

## 15. Código comentado quando pertinente

Não é necessário código de aplicação neste capítulo. Para evitar ambiguidades posteriores, o contrato de identidade a preservar na Lambda é:

```python
# Exemplo conceitual para Lambda proxy de API Gateway REST com Cognito authorizer.
claims = (event.get("requestContext", {})
          .get("authorizer", {})
          .get("claims", {}))
user_id = claims.get("sub")
if not user_id:
    # Falhar fechado: não aceitar userId enviado pelo cliente como substituto.
    raise PermissionError("Claim sub ausente")
```

Esse fragmento ilustra apenas de onde vem o identificador de usuário. O código final deve tratar a ausência de claims como resposta apropriada de autorização, validar evento conforme o fluxo e aplicar ownership em cada leitura/escrita. Não aceite `userId` de JSON, query string, cabeçalho arbitrário ou `{id}` para definir proprietário. Em DynamoDB, `userId` é chave de partição e `itemId` chave de ordenação no esquema deste manual. Se a aplicação produzir números `Decimal` vindos do DynamoDB, converta-os explicitamente para valores JSON compatíveis antes da serialização; não dependa de serializador padrão que não reconheça `Decimal`.

## 16. Console AWS

No console, confirme o seletor de conta e região antes de abrir Cognito, API Gateway, Lambda ou DynamoDB. O console pode reter a última região selecionada, portanto não presuma que uma página está em `us-east-1`.

Em IAM Identity Center, peça ao administrador o permission set de desenvolvimento. Em IAM, confira identidades/roles sem criar usuário raiz de rotina. No DynamoDB, se optar por laboratório visual, crie `Records` com `userId` como partition key (String) e `itemId` como sort key (String), confirme modo de capacidade/custo e tags de ambiente. Não habilite dados de produção nem publique acesso de tabela para Postman: a API deve mediar o acesso.

Para Cognito e API Gateway, crie recursos somente nos capítulos pertinentes. No REST API, selecione explicitamente tipo Cognito User Pools para o autorizador, associe User Pool da mesma região e vincule-o aos métodos necessários. Escopos configurados alteram a expectativa do token para access token; sem scopes, o authorizer usa ID token conforme documentação [5].

## 17. Integrações

A integração prevista é: API Gateway REST encaminha uma chamada autorizada como evento proxy à Lambda; a Lambda obtém credenciais temporárias da role de execução e acessa DynamoDB. As rotas de aplicação são `/records` e `/records/{id}`. Cognito autentica usuário e o API Gateway valida token; lógica de negócio/ownership permanece na Lambda.

Postman chama a URL HTTPS da API usando token Cognito como Bearer, não usando AWS Signature para essa API Cognito-protegida. AWS Signature (SigV4) é outra forma de autenticação, aplicável quando o método está configurado para `AWS_IAM`; não confunda com o autorizador Cognito. Para teste da API Cognito, configure em Postman `Authorization` → `Bearer Token` e valor `<COGNITO_ID_TOKEN_OU_ACCESS_TOKEN_CONFORME_CONFIGURACAO>`, mantendo-o fora de exportações compartilhadas. Postman também documenta AWS Signature e requer session token quando as credenciais temporárias são utilizadas [6], mas isso não substitui o token do User Pool para este fluxo.

## 18. Segurança

Aplique estes controles desde o laboratório:

- Proteja usuário raiz com MFA forte e senha exclusiva; não crie access keys raiz nem use raiz no dia a dia.
- Prefira federação/IAM Identity Center e credenciais temporárias. Exija MFA para identidades humanas conforme política da organização.
- Conceda privilégio mínimo a usuários, permission sets e roles. Separe role de operador e role de execução Lambda. Limite a role da função a ações necessárias e ao ARN específico da tabela `Records`; acrescente acesso ao índice apenas se realmente usado.
- Não coloque credenciais AWS em código, imagens, histórico de shell, Postman, issue, repositório ou logs. Use role de execução para o workload Lambda; não injete chaves de usuário em variáveis de ambiente.
- Proteja tokens Cognito como credenciais: não os registre em logs, não os envie em screenshots, use tokens de teste e remova-os de ambientes compartilhados. Não use client secret em app cliente público; escolha configuração de cliente adequada ao fluxo aprovado.
- O autorizador autentica/valida token, mas não implementa propriedade por registro. A Lambda deve extrair `sub` de `event.requestContext.authorizer.claims` em Lambda proxy REST e vincular os itens ao usuário. Nunca confie em `userId` do request. Um usuário não pode obter nem alterar itens de outro usuário trocando `{id}`.
- Não habilite permissões públicas de leitura/escrita na tabela. CORS não é mecanismo de autenticação/autorização.
- Habilite criptografia e logging/monitoramento segundo políticas corporativas; minimize conteúdo sensível em logs e retenção. Revise políticas com ferramentas de análise e remova permissões/credenciais sem uso.
- No Postman, evite sincronizar segredos em workspace público/compartilhado e use Vault ou mecanismo seguro compatível. Exporte coleções sem tokens e valores sensíveis.

AWS recomenda MFA, credenciais temporárias, privilégio mínimo e revisão regular de acesso [1]. Produção requer revisão formal das policies, threat modeling e observabilidade, não apenas seguir esta lista.

## 19. Testes

Execute os testes de preparação antes de implementar a aplicação:

1. `aws --version` apresenta CLI v2.
2. `aws sso login --profile records-dev` conclui sem erro e `aws sts get-caller-identity --profile records-dev --region us-east-1` aponta para conta autorizada.
3. `aws configure get region --profile records-dev` retorna `us-east-1` (ou a região aprovada, se deliberadamente diferente).
4. `aws dynamodb list-tables --profile records-dev --region us-east-1` completa. Em conta sem tabelas, lista vazia é resultado válido.
5. Se criou `Records`, `describe-table` confirma PK/SK string e status ACTIVE.
6. Confirme que CLI e Postman não têm credenciais estáticas embutidas ou valores exportados. A coleção Postman ainda pode ficar sem URL/token até a API existir.

Não teste ownership enviando `userId` falso como prova de que o sistema é seguro antes da implementação; esse teste deve ser feito depois, esperando que o servidor ignore/rejeite o valor e use `sub` validado.

## 20. Validação

Considere a preparação aprovada quando: usuário/conta/região foram confirmados; MFA raiz está habilitado; identidade humana tem acesso mínimo por caminho aprovado; CLI é v2 e o perfil nomeado funciona; chamadas de leitura autorizadas funcionam; não há secrets commitados; e os nomes/chaves estão registrados sem segredos. Para laboratório com tabela criada, confirme `Records`, `userId` (String) e `itemId` (String), na região pretendida.

Para evitar erro de região, inclua explicitamente `--region us-east-1` nas chamadas de CLI e confira console/API endpoints. Para produção, obtenha aprovação do owner de segurança e plataforma antes de avançar.

## 21. Troubleshooting

**`aws: command not found`**: verifique se o instalador correspondente à arquitetura concluiu, reabra terminal e inspecione PATH. Se houver AWS CLI v1 e v2, confira qual executável é chamado com `which aws` (Linux/macOS) ou `where aws` (Windows) e siga instruções oficiais de migração.

**`aws --version` mostra `aws-cli/1`**: instalou ou está priorizando v1. Instale v2 pelo caminho oficial e ajuste PATH; não apague `.aws` ao corrigir binário.

**`Unable to locate credentials`**: confira nome do perfil, execute `aws configure list-profiles`, depois `aws sso login --profile records-dev`. Verifique variável `AWS_PROFILE` e não contorne o erro copiando chaves de outra pessoa.

**SSO não abre/não autentica**: confirme Start URL e região SSO fornecidos pelo administrador, conectividade HTTPS, acesso ao portal e relógio do sistema. Complete autorização no navegador correto. Se o token expirou, faça login novamente. Para restrições de navegador, siga a opção de autorização documentada pela CLI e política da organização.

**`AccessDenied`**: identidade autenticada, permissão insuficiente ou restrição SCP/boundary/política. Registre ação, recurso, conta e região para o administrador; solicite menor permissão necessária. Não troque para `AdministratorAccess` como solução permanente.

**Recurso não aparece no console/CLI**: confira conta, região, perfil, nome exato e eventual atraso de criação. Recursos de regiões diferentes não aparecem no seletor atual.

**`ResourceInUseException` ao criar tabela**: tabela com esse nome já existe; use `describe-table` e não a remova sem aprovação. **`ValidationException`**: revise nomes, tipo de atributo `S`, chave HASH/RANGE e sintaxe da CLI.

**TLS/proxy/DNS**: confirme acesso HTTPS aos endpoints AWS e ao domínio corporativo/SSO, cadeia de certificados e proxy autorizado. Não desative validação TLS para “resolver”. Consulte equipe de rede para allowlist e endpoints necessários.

**Postman recebe 401/403 após a API estar pronta**: verifique se token não expirou, se é do User Pool correto, se o método REST está vinculado ao autorizador e se token é ID token quando não há scopes ou access token com scopes quando estes existem. Confirme cabeçalho `Authorization: Bearer ...`, URL de estágio e região. Não confunda a falha de autorização Cognito com `AWS_IAM`/SigV4.

## 22. Boas práticas

Nomeie perfis por finalidade e ambiente (`records-dev`), não por credencial. Use tags consistentes como `Project=records`, `Environment=dev` e `Owner=<RESPONSAVEL>`, conforme política local. Inclua `--profile` e `--region` em comandos de alteração; leia o plano antes de executar. Não use valores de produção em laboratório.

Mantenha role Lambda dedicada e restrita à tabela e operações necessárias. Não conceda `dynamodb:*` global. Evite criar índices antes de validar padrão de acesso. Teste e documente a seleção de token no authorizer REST. Faça deploy por infraestrutura como código no fluxo definido pelos próximos capítulos, com revisão de mudanças. Registre data de criação e proprietário dos recursos temporários para limpeza.

## 23. Operação

Durante o desenvolvimento, renove sessão SSO quando necessário e confirme perfil antes de mudanças. Acompanhe CloudTrail e logs de serviço segundo governança da conta; nunca coloque JWT ou conteúdo sensível em logs. Monitore custos e recursos órfãos. Ao concluir laboratório, exporte apenas material sem segredos, invalide tokens de teste quando aplicável e apague recursos somente após confirmar que não são compartilhados nem necessários.

Em produção, estabeleça processo de resposta a incidentes e revogação de sessões/credenciais, revisão periódica de IAM, alarmes, retenção, backups/recuperação e implantação com rollback. A operação detalhada da API e da tabela deve ser especificada nos capítulos de deployment/operação do manual.

## 24. Checklist

- [x] Conta autorizada e ambiente (laboratório, desenvolvimento ou produção) identificados.
- [x] Região de implantação registrada; exemplos usam `us-east-1`.
- [x] Usuário raiz protegido com MFA, sem access keys raiz e fora das tarefas diárias.
- [x] Acesso humano usa IAM Identity Center/credenciais temporárias ou alternativa corporativa aprovada.
- [x] AWS CLI v2 instalada e versão confirmada.
- [x] Perfil nomeado `records-dev` autenticado e `get-caller-identity` validado.
- [x] Comandos críticos usam perfil e região explícitos.
- [x] Nenhuma credencial ou token real foi incluído em arquivo, Postman compartilhado ou repositório.
- [x] Contrato registrado: `Records`, `userId` String PK, `itemId` String SK; `status-index` apenas se necessário.
- [x] Cognito User Pool, API Gateway REST e Lambda não foram confundidos com alternativas HTTP API.
- [x] Planejado que ownership vem do claim `sub` validado na Lambda, nunca de `userId` do request.
- [x] Role Lambda separada e de privilégio mínimo; Decimal DynamoDB será convertido ao serializar JSON.
- [x] Orçamento/custos, logs, tags e limpeza do laboratório foram considerados.

## 25. Referências oficiais

1. AWS IAM, *Security best practices in IAM*:
<br>https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html
<br>

2. AWS CLI, *Installing or updating to the latest version of the AWS CLI*:
<br>https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html
<br>

3. AWS CLI, *Configuring IAM Identity Center authentication with the AWS CLI*:
<br>https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html
<br>

4. AWS CLI, *Setting up the AWS CLI*:
<br>https://docs.aws.amazon.com/cli/latest/userguide/getting-started-quickstart.html
<br>

5. API Gateway, *Control access to REST APIs using Amazon Cognito user pools as an authorizer*:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

6. Postman, *Authenticate with AWS Signature authentication workflow*:
<br>https://learning.postman.com/docs/sending-requests/authorization/aws-signature/
<br>

7. AWS Lambda, *Building Lambda Event Functions with Python*:
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-python.html
<br>

8. DynamoDB, *Create a table*:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GettingStarted.CreateTable.html
<br>

9. API Gateway, *Integrate a REST API with an Amazon Cognito user pool*:
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-enable-cognito-user-pool.html
<br>

10. DynamoDB, *Supported data types and naming rules*:
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.NamingRulesDataTypes.html
<br>

Consulte a documentação em HTTPS acima para verificar mudanças de console, comandos, preços, cotas e runtimes. A disponibilidade de versão depende do serviço e da região e pode mudar após a publicação deste manual.

## 26. Conclusão

Com conta, identidade, região, ferramentas e parâmetros validados, a implementação poderá avançar sem misturar credenciais humanas, autenticação Cognito e permissões de workload. A região de exemplo permanece `us-east-1`; o conjunto de dados mantém tabela `Records` com chaves string `userId` e `itemId`, e o GSI `status-index` é opcional. Antes de expor `/records` ou `/records/{id}`, implemente autenticação Cognito no REST API e autorização de ownership na Lambda com `sub` validado, tratando explicitamente a conversão de `Decimal` para JSON.

**Observação sobre runtime:** Python 3.12 é apenas uma opção a verificar, não uma garantia permanente. Na data de implantação, consulte a página oficial de runtimes AWS Lambda e confirme que `python3.12` ainda é suportado na região/ambiente escolhido; selecione um runtime atualmente suportado e teste dependências e comportamento antes de produção [7].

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
