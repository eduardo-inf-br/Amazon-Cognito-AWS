# 12. Criação e configuração do Amazon Cognito

## 1. Título

**Capítulo 12 — Criação e configuração do Amazon Cognito** para a API REST Serverless `records`.

## 2. Objetivos

Ao final, você terá um Amazon Cognito User Pool para autenticar usuários, um app client público sem segredo para Authorization Code com PKCE, domínio e callback para Managed Login (Hosted UI), usuários/grupos de laboratório e um roteiro de integração com API Gateway REST e Postman. Também saberá distinguir autenticação de autorização de negócio e validar os tokens e claims consumidos pela Lambda `RecordsApiFunction`.

## 3. Pré-requisitos

Tenha uma conta AWS de laboratório ou de desenvolvimento, permissão IAM para administrar Cognito User Pools e recursos de API Gateway, AWS CLI v2 configurada e uma região definida. Os exemplos usam `us-east-1`; substitua-a consistentemente se sua implantação estiver em outra região. Confirme a identidade e região antes de executar comandos:

```bash
aws sts get-caller-identity
aws configure get region
aws cognito-idp help
```

Instale/atualize o AWS CLI seguindo a documentação oficial; não cole credenciais em scripts. Para executar o fluxo Postman, instale Postman e tenha acesso à API já implantada. O valor `https://oauth.pstmn.io/v1/callback` é callback do Postman; não é URL da API.

## 4. Introdução

Amazon Cognito User Pools gerenciam o diretório e autenticação de usuários e emitem tokens. Neste capítulo, Cognito autentica quem chama as rotas `/records` e `/records/{id}`. O API Gateway REST valida o token por um autorizador `COGNITO_USER_POOLS`. A função `RecordsApiFunction` continua responsável por regras de negócio, incluindo limitar cada usuário aos próprios registros.

A configuração abaixo é adequada para laboratório e fornece uma base para produção, não um perfil universal de produção. Não compartilhe usuário, senha, token, código de autorização, `code_verifier` ou dados pessoais. IDs, domínios e URLs de API mostrados como placeholders devem ser substituídos pelos valores gerados no seu ambiente.

## 5. Conceitos

- **User Pool**: diretório de usuários e configuração de autenticação, atributos, política de senha, verificação e MFA.
- **App client**: configuração de um aplicativo que usa o User Pool. Um cliente público executado em Postman, navegador ou dispositivo não consegue guardar segredo. Para ele, use `--no-generate-secret` e Authorization Code com PKCE; nunca embuta client secret no cliente.
- **Managed Login / Hosted UI**: páginas hospedadas de entrada e endpoints OAuth do domínio do User Pool. A disponibilidade e os controles visuais dependem das configurações de branding do app client.
- **Authorization Code + PKCE**: fluxo OAuth em que o cliente envia um desafio derivado de um verificador aleatório e prova o verificador na troca do código por tokens. Use `S256`; não coloque o verificador no URL inicial.
- **ID token**: identidade autenticada, destinado a comunicar claims do usuário ao cliente. **Access token**: autorização de acesso, contendo escopos OAuth quando configurados. Não os trate como intercambiáveis.
- **Cognito User Pools authorizer**: tipo tradicional de autorizador de **API Gateway REST API**, `COGNITO_USER_POOLS`. Não é o JWT authorizer de API Gateway HTTP API.
- No autorizador Cognito de REST API, método sem authorization scopes usa ID token; método com scopes OAuth configurados valida access token e exige correspondência de escopo. Na integração Lambda proxy REST, claims validadas são disponibilizadas em `event.requestContext.authorizer.claims`.
- A claim `sub` identifica o principal do User Pool. A Lambda deve derivar `userId` exclusivamente dessa claim validada, nunca de body, query string, path ou header fornecido pelo chamador.

## 6. Arquitetura

```mermaid
sequenceDiagram
    participant P as Postman / cliente público
    participant C as Cognito Managed Login
    participant G as API Gateway REST
    participant L as RecordsApiFunction
    participant D as DynamoDB Records
    P->>C: Authorization Code + PKCE (S256)
    C-->>P: code no callback
    P->>C: POST /oauth2/token + code_verifier
    C-->>P: ID token e access token
    P->>G: Authorization: Bearer <token>
    G->>G: COGNITO_USER_POOLS valida token
    G->>L: evento proxy com claims.sub
    L->>L: userId = claims.sub; aplica ownership
    L->>D: consulta/grava userId + itemId
    D-->>L: item(s)
    L-->>P: resposta HTTP
```

O modelo de dados da API permanece `Records`: tabela DynamoDB `Records`, chave de partição string `userId`, chave de ordenação string `itemId`, e GSI opcional `status-index`. O Cognito não cria nem substitui a tabela. O escopo do capítulo é configurar identidade; a criação do autorizador e sua associação aos métodos da API deve ser concluída na integração do API Gateway.

## 7. Componentes

O fluxo envolve Cognito User Pool, domínio de login do User Pool, app client público, usuários e grupos opcionais; API Gateway **REST API** com `COGNITO_USER_POOLS`; `RecordsApiFunction` integrada como Lambda proxy; DynamoDB `Records`; Postman como cliente de teste. A tabela usa `userId` e `itemId` strings; `status-index` é opcional e não é configuração do Cognito.

## 8. Requisitos

Defina previamente nome de ambiente, região, email de teste que você controla, callback permitido e política MFA compatível com a experiência de entrada. Para laboratório com Postman, o callback permitido é `https://oauth.pstmn.io/v1/callback`. Cadastre somente callbacks sob seu controle e exatamente iguais aos usados na aplicação. URLs OAuth usam HTTPS.

Em produção, use domínios e callbacks pertencentes à aplicação, planejamento de recuperação de conta e MFA, monitore custos/limites e proteja dados pessoais. Não use o domínio, usuário ou senha de laboratório em produção. O envio de email/SMS depende da configuração e capacidade de entrega da conta/região; SMS pode requerer configurações adicionais de SNS/Pinpoint e aprovação aplicável.

## 9. Preparação

Escolha perfil e região explicitamente. Exemplo:

```bash
export AWS_PROFILE='<PERFIL_AWS>'
export AWS_REGION='us-east-1'
aws sts get-caller-identity --profile "$AWS_PROFILE"
```

Os nomes `<...>` são placeholders, não valores literais. Use uma conta/ambiente isolado para laboratório. Prepare callback Postman. Não adicione `client_secret` a variáveis compartilhadas ou ao workspace.

## 10. Instalação

Não há pacote de Cognito para instalar na Lambda neste capítulo: a validação do token ocorre no autorizador do API Gateway. Instale AWS CLI v2 e Postman conforme seus sistemas operacionais e documentação oficial. Use Python 3.12 somente se os capítulos do projeto implantarem Lambda nesse runtime; antes de escolher runtime, verifique a lista de runtimes Lambda atualmente suportados na região/serviço. Este capítulo não exige código Python nem SDK para realizar o login Hosted UI.

## 11. Configuração

No console AWS, abra **Amazon Cognito > User pools > Create user pool**. Configure login por email (ou outro identificador decidido pelo projeto), exija verificação do email se esse for o fluxo escolhido, escolha política de senha adequada ao risco e defina MFA conscientemente. Para laboratório, MFA opcional evita bloquear o primeiro teste; em produção, escolha MFA e onboarding após analisar requisitos de risco, recuperação e suporte. MFA obrigatório exige que usuários concluam o cadastro de fator antes de autenticar. Cognito oferece opções de segundo fator conforme configuração e elegibilidade; confirme os métodos disponíveis na documentação e console da região. Não presuma que MFA opcional será automaticamente solicitado pelo Managed Login.

Crie um app client nomeado `records-postman-public` ou equivalente. Selecione cliente público, sem segredo. Habilite OAuth 2.0, Authorization Code grant e apenas os escopos necessários, em geral `openid` e, se for necessário receber email, `email`. Registre callback `https://oauth.pstmn.io/v1/callback`; registre logout URL somente se for realmente usada. Habilite Managed Login/branding conforme o console exigir e crie um domínio Cognito disponível na região, escolhendo prefixo único ainda não utilizado ou domínio próprio configurado. O prefixo/domínio gerado é específico à conta e à região.

No API Gateway REST, crie ou selecione um autorizador Cognito do tipo User Pools, token source `Authorization`, associado ao User Pool da mesma região conforme suportado. Associe-o aos métodos de `/records` e `/records/{id}`. Para a configuração simples baseada em ID token, deixe authorization scopes vazios. Se configurar escopos OAuth no método, o request deve usar access token e conter um dos escopos aceitos. Implante/reimplante o stage após alterações.

## 12. Parametrização

Registre os valores abaixo em configuração segura por ambiente: `<AWS_REGION>` (aqui `us-east-1`), `<USER_POOL_ID>`, `<APP_CLIENT_ID>`, `<COGNITO_DOMAIN>` (host completo sem `https://`), `<API_BASE_URL>` (endpoint de stage REST), callback e nome do stage. IDs e URLs são placeholders conspícuos neste documento; nunca os copie como se fossem recursos existentes. `APP_CLIENT_ID` não é segredo. Senhas, tokens e eventuais credenciais administrativas são segredos e não devem ir para Git, logs ou documentação.

No backend, o User Pool configurado no autorizador deve ser o mesmo emissor que criou o token. A Lambda proxy lê `event['requestContext']['authorizer']['claims']['sub']` após o API Gateway validar o token. Trate ausência de claims como falha de autorização/integração, não como motivo para aceitar `userId` enviado pelo cliente. Toda gravação e leitura de item deve particionar pela claim `sub`.

## 13. Exemplos

Endpoint de autorização (modelo, substitua todos os placeholders):

```text
https://<COGNITO_DOMAIN>/oauth2/authorize?response_type=code&client_id=<APP_CLIENT_ID>&redirect_uri=https%3A%2F%2Foauth.pstmn.io%2Fv1%2Fcallback&scope=openid+email&code_challenge=<DESAFIO_BASE64URL>&code_challenge_method=S256
```

Após login, Cognito redireciona ao callback com `code` e `state`. O cliente troca o código no endpoint `https://<COGNITO_DOMAIN>/oauth2/token`, com `grant_type=authorization_code`, `client_id`, `redirect_uri`, `code` e `code_verifier`, usando `application/x-www-form-urlencoded`. Com app client público, não envie `client_secret` nem autenticação Basic de client secret. Valide `state` no cliente e proteja o verificador; Postman pode gerenciar o fluxo OAuth na interface.

Ao chamar a API, use um dos tokens apropriados ao tipo de método:

```http
Authorization: Bearer <ID_TOKEN_SEM_SCOPES>
```

ou, para método com scopes OAuth:

```http
Authorization: Bearer <ACCESS_TOKEN_COM_SCOPE_EXIGIDO>
```

O token não deve ser enviado em query string. Em produção, evite imprimir tokens em console, traces, screenshots ou logs.

## 14. CLI completo quando pertinente

Os comandos seguintes criam o User Pool, o domínio e o cliente público e permitem criar grupo e usuário de laboratório. Requerem AWS CLI v2, permissões IAM `cognito-idp:*` apropriadas e placeholders substituídos. Eles **não** configuram API Gateway nem sua Lambda. Confira a sintaxe com `aws cognito-idp <comando> help` na versão instalada. Comandos de criação geram recursos faturáveis/gerenciáveis; aplique política de retenção e proteção contra exclusão em produção.

Crie o arquivo de configuração do pool. `email` é atributo de login/verificação neste exemplo; a política abaixo é um exemplo inicial, não uma recomendação normativa universal. `DeletionProtection=ACTIVE` reduz exclusão acidental, mas requer desativação deliberada antes de apagar o pool:

```bash
cat > /tmp/records-user-pool.json <<'JSON'
{
  "PoolName": "records-users-<AMBIENTE>",
  "DeletionProtection": "ACTIVE",
  "UsernameAttributes": ["email"],
  "AutoVerifiedAttributes": ["email"],
  "Policies": {
    "PasswordPolicy": {
      "MinimumLength": 12,
      "RequireUppercase": true,
      "RequireLowercase": true,
      "RequireNumbers": true,
      "RequireSymbols": true,
      "TemporaryPasswordValidityDays": 7
    }
  },
  "MfaConfiguration": "OPTIONAL",
  "AccountRecoverySetting": {
    "RecoveryMechanisms": [
      {"Priority": 1, "Name": "verified_email"}
    ]
  }
}
JSON

POOL_ID=$(aws cognito-idp create-user-pool \
  --cli-input-json file:///tmp/records-user-pool.json \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query 'UserPool.Id' --output text)
printf 'POOL_ID=%s\n' "$POOL_ID"
```

`--cli-input-json` recebe a configuração completa; `--query` seleciona o ID retornado; `--output text` facilita atribuí-lo à variável; `--region` e `--profile` tornam o destino explícito. Resultado esperado: um ID com formato de pool e registrado em `POOL_ID`. Valide:

```bash
aws cognito-idp describe-user-pool --user-pool-id "$POOL_ID" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query 'UserPool.{Id:Id,Name:Name,MfaConfiguration:MfaConfiguration,DeletionProtection:DeletionProtection}'
```

Crie um domínio prefixado substituindo `<PREFIXO_GLOBAL_UNICO>` por nome elegível ainda disponível. Prefixo indisponível exige escolher outro. O endpoint Hosted UI só fica pronto após criação bem-sucedida e eventual configuração de branding requerida:

```bash
aws cognito-idp create-user-pool-domain \
  --user-pool-id "$POOL_ID" \
  --domain '<PREFIXO_GLOBAL_UNICO>' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

Crie app client público com Authorization Code, callback Postman e sem segredo. No CLI, operações por API podem exigir configuração de branding para disponibilizar as páginas Managed Login/Hosted UI; `create-user-pool-client` não deve ser interpretado como prova de que a página já está pronta. A configuração `AllowedOAuthFlowsUserPoolClient` habilita OAuth no app client; `AllowedOAuthFlows` seleciona `code`; `AllowedOAuthScopes` restringe escopos:

```bash
CLIENT_ID=$(aws cognito-idp create-user-pool-client \
  --user-pool-id "$POOL_ID" \
  --client-name 'records-postman-public-<AMBIENTE>' \
  --no-generate-secret \
  --allowed-o-auth-flows-user-pool-client \
  --allowed-o-auth-flows code \
  --allowed-o-auth-scopes openid email \
  --callback-urls 'https://oauth.pstmn.io/v1/callback' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query 'UserPoolClient.ClientId' --output text)
printf 'CLIENT_ID=%s\n' "$CLIENT_ID"
```

Verifique cliente e ausência de secret: a saída consulta somente nome, ID e flags OAuth, sem imprimir campos sensíveis:

```bash
aws cognito-idp describe-user-pool-client \
  --user-pool-id "$POOL_ID" --client-id "$CLIENT_ID" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query 'UserPoolClient.{ClientId:ClientId,ClientName:ClientName,HasSecret:ClientSecret!=null,OAuthEnabled:AllowedOAuthFlowsUserPoolClient,Flows:AllowedOAuthFlows,Scopes:AllowedOAuthScopes,Callbacks:CallbackURLs}'
```

Se o CLI/serviço rejeitar expressão da consulta, consulte a resposta completa com cuidado e verifique que `ClientSecret` está ausente. Se retornar secret, descarte o app client e crie um público com `--no-generate-secret`; nunca distribua o valor.

Crie grupo opcional para organizar usuários. Grupos podem ser refletidos em claims, mas não implementam por si só autorização de ownership nem regras na Lambda:

```bash
aws cognito-idp create-group \
  --user-pool-id "$POOL_ID" --group-name 'records-readers' \
  --description 'Grupo de laboratório para usuários Records' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

Crie usuário de teste usando endereço controlado. O comando `admin-create-user` cria usuário administrativo e pode enviar convite conforme configuração. Não coloque senha real em linha de comando ou histórico. Para definir senha permanente em laboratório, solicite-a interativamente e passe-a sem eco; os argumentos de processos ainda podem ser observáveis localmente, portanto prefira fluxo de inscrição/alteração seguro em produção:

```bash
read -r -p 'Email de teste controlado: ' TEST_EMAIL
aws cognito-idp admin-create-user \
  --user-pool-id "$POOL_ID" \
  --username "$TEST_EMAIL" \
  --user-attributes Name=email,Value="$TEST_EMAIL" \
  --desired-delivery-mediums EMAIL \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

Para usar senha temporária, conclua `NEW_PASSWORD_REQUIRED` no primeiro login; o fluxo exato depende da interface utilizada. Associe o usuário ao grupo:

```bash
aws cognito-idp admin-add-user-to-group \
  --user-pool-id "$POOL_ID" --username "$TEST_EMAIL" \
  --group-name 'records-readers' \
  --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

Valide usuários/grupo sem expor dados além do necessário:

```bash
aws cognito-idp admin-get-user --user-pool-id "$POOL_ID" --username "$TEST_EMAIL" \
  --region "$AWS_REGION" --profile "$AWS_PROFILE" \
  --query '{Username:Username,Enabled:Enabled,Status:UserStatus}'
aws cognito-idp list-users-in-group --user-pool-id "$POOL_ID" \
  --group-name 'records-readers' --region "$AWS_REGION" --profile "$AWS_PROFILE"
```

Erros frequentes: `AccessDeniedException` indica permissão IAM ou perfil errado; `InvalidParameterException` normalmente aponta callback, fluxo, escopo, formato ou combinação de configuração incompatível; conflito de domínio requer prefixo disponível; configuração de MFA/SMS pode exigir permissões e configuração de entrega. Corrija a causa e repita somente a operação necessária. Não use `--no-verify-ssl` como correção.

## 15. Código comentado quando pertinente

Não aplicável à criação/configuração do Cognito: neste capítulo, Cognito e API Gateway validam tokens antes da função proxy. A Lambda deve, contudo, seguir este contrato lógico: ler `sub` de `event.requestContext.authorizer.claims`, rejeitar ausência de claim e usar esse valor como `userId` em todas as operações DynamoDB. Não copie `userId` do corpo do request. Este capítulo não substitui o código da API nem inclui validação JWT manual redundante.

## 16. Console

No console, abra User Pools e confirme: pool correto/região correta; atributos e verificação de email; política de senha; MFA; app client público sem secret; Authorization Code habilitado; escopos mínimos; callback Postman exato; domínio ativo e login gerenciado/branding acessível. Para grupos, crie o grupo e associe apenas usuários de teste. Na tela de usuário, confira status confirmado e atributos verificados sem expor dados em capturas.

Na API Gateway console, o recurso deve ser uma **REST API**. Em **Authorizers**, crie autorizador Cognito e selecione User Pool. Defina token source `Authorization`. Em **Method request**, escolha o autorizador nos métodos protegidos e mantenha escopos vazios se pretende enviar ID token. Se adicionar escopos, envie access token que contenha escopo permitido. Salve e implante novamente o stage. Um teste bem-sucedido no console do authorizer não substitui o teste de integração ponta a ponta.

## 17. Integrações

**Postman:** configure Authorization do tipo OAuth 2.0 para obter token novo; use grant type Authorization Code, callback `https://oauth.pstmn.io/v1/callback`, Auth URL `https://<COGNITO_DOMAIN>/oauth2/authorize`, Access Token URL `https://<COGNITO_DOMAIN>/oauth2/token`, Client ID `<APP_CLIENT_ID>`, Client Secret em branco, scopes `openid email` e PKCE habilitado com método `S256`. Os rótulos da interface podem variar por versão. Inicie a aquisição de token e complete login no domínio Cognito. Confirme que Postman retorna tokens sem exigir client secret. Configure request `GET <API_BASE_URL>/records` e selecione token apropriado na aba Authorization. A URL API é endpoint REST implantado, não endpoint do User Pool.

**API Gateway REST:** `COGNITO_USER_POOLS` valida token e fornece claims no evento proxy. Sem scopes, envie ID token; com scopes, envie access token e declare escopos no método. Esse mecanismo é diferente de configurar JWT authorizer de HTTP API. Redeploy é necessário para propagar alterações no stage.

**Lambda e DynamoDB:** a integração proxy passa claims validadas em `event.requestContext.authorizer.claims`. Derive `userId` de `sub` e acesse a tabela `Records` usando partition key `userId` e sort key `itemId`. Ao serializar respostas DynamoDB, considere `Decimal`: o serializador JSON padrão do Python não serializa `Decimal` automaticamente. Isso é responsabilidade do capítulo da API, não do Cognito.

## 18. Segurança

Nunca crie ou distribua client secret para o cliente público. Authorization Code com PKCE protege o código interceptado, mas não elimina XSS, malware, vazamento de token ou necessidade de armazenamento seguro. Use `state`, callback exato e HTTPS; use apenas escopos necessários; minimize validade de tokens de acordo com risco/usabilidade; rotacione/revogue sessões conforme o plano do serviço. Evite tokens em URLs, logs, tickets e screenshots.

O autorizador comprova autenticação e validação do token; não garante que um usuário só acesse seus próprios itens. A Lambda deve impor ownership em cada operação, usando apenas a claim `sub` validada para `userId`. Nunca permita que parâmetro de request sobrescreva a identidade. Grupos e claims não substituem política de autorização de negócio.

Em produção, habilite proteção contra exclusão, controle IAM de privilégio mínimo, domínio/callbacks próprios, MFA e recuperação planejados, processo de onboarding e monitoramento. Proteja informações de usuário e teste a entrega de email. Não use `--no-verify-ssl`, tokens estáticos compartilhados ou segredos em arquivos versionados. A configuração de MFA deve considerar recuperação: o fator preferido pode afetar o canal de recuperação de senha.

## 19. Testes

1. No Postman, obtenha token pelo Authorization Code com PKCE S256. Confirme que não é solicitado client secret e que o redirect é exatamente o cadastrado.
2. Chame `GET <API_BASE_URL>/records` com ID token quando método não tem scopes. Esperado: resposta da aplicação, normalmente `200`, ainda que lista vazia.
3. Chame `POST <API_BASE_URL>/records` com corpo válido do contrato da API, sem definir `userId` como autoridade. Esperado: criação associada ao `sub` do token.
4. Consulte `GET <API_BASE_URL>/records/<ITEM_ID>` e verifique item do próprio usuário. Com outro usuário de teste, o item não deve ser revelado: resposta `404` ou `403` conforme política documentada da API.
5. Remova token ou use token inválido/expirado. Esperado: rejeição de autorização, tipicamente `401`/`403` no gateway conforme caso; a Lambda não deve processar uma identidade não validada.
6. Se o método usa scope OAuth, repita com access token que contenha scope; token sem scope esperado deve falhar. Não conclua teste de access token sem configurar scopes no método.
7. Teste tentativa de injetar `userId` de outra pessoa em body/query/path: Lambda deve ignorá-lo como fonte de identidade ou rejeitar o request e nunca retornar/gravar dados de outro principal.

Não registre bearer tokens em evidência de teste. Utilize usuários/dados descartáveis e remova recursos de laboratório ao final segundo política de proteção.

## 20. Validação

Confirme todos os itens: User Pool existe na região da API; email e verificação seguem fluxo definido; política de senha aplicada; MFA conforme decisão; app client é público e sem secret; `code` e PKCE S256 estão habilitados; callback corresponde byte a byte; domínio responde; Postman recebe token; autorizador é `COGNITO_USER_POOLS` na REST API; methods têm scopes vazios para ID token ou scopes explícitos para access token; stage foi implantado; `claims.sub` chega à Lambda; ownership usa somente `sub`; registros DynamoDB são particionados por `userId`; respostas que contêm números decimais são convertidas de `Decimal` para tipos JSON suportados.

## 21. Troubleshooting

- **`redirect_mismatch`/callback inválido:** compare URI inteira, protocolo, caminho e barra final entre app client e Postman; salve e repita.
- **Domínio não resolve ou login não abre:** confirme estado do domínio, região, prefixo e configuração de branding/Managed Login do app client; não confunda domínio da API com domínio Cognito.
- **OAuth/client inválido ou fluxo não permitido:** confirme OAuth habilitado, Authorization Code ativo, Client ID do mesmo pool e escopos permitidos.
- **Postman solicita secret:** confirme que selecionou o client ID público correto, apague o campo secret e verifique que o client foi criado sem geração de segredo. Não use secret no cliente.
- **Token rejeitado pelo authorizer:** confira região/User Pool configurados, endpoint/stage, token válido e header `Authorization: Bearer ...`. Verifique se método sem scopes recebeu ID token; com scopes, access token com escopo.
- **`401` ao usar access token sem scopes:** o método sem authorization scopes trata token como ID token. Configure scopes no método e solicite escopos aplicáveis ou use ID token conforme o modo escolhido.
- **`403`/scope insuficiente:** confira scopes declarados no método e claim `scope` do access token; scopes do OAuth devem ser configurados no pool/client conforme necessário.
- **Lambda recebe claims ausentes:** confirme integração proxy REST, authorizer associado ao método e deployment recente; inspecione logs sem expor tokens. Não faça fallback para `userId` enviado pelo cliente.
- **Usuário não consegue entrar:** confira confirmação/estado, email de verificação, senha temporária e eventual desafio MFA ou troca de senha. Use recuperação administrativa segura.
- **Email/SMS não chega:** confira canal, endereço verificado, limites e configuração de entrega da região; para SMS verifique requisitos de SNS/Pinpoint e sandbox. Prefira email de laboratório acessível.
- **CLI retorna AccessDenied:** confirme perfil, conta, região e permissões necessárias. Não amplie IAM permanentemente para `*` apenas para contornar erro.
- **JSON da Lambda falha com `Decimal`:** é problema de serialização na aplicação após leitura DynamoDB, não falha Cognito; normalize valores Decimal antes da resposta.

## 22. Boas práticas

Separe pools e clients por ambiente conforme estratégia do produto; use naming e tags consistentes; mantenha callbacks mínimos e exatos; habilite somente grant e scopes usados; use PKCE S256; mantenha client público sem secret. Em produção, configure MFA, recuperação, proteção contra exclusão, entrega de email e monitoramento como decisões explícitas e testadas. Faça testes de propriedade entre usuários e acesso negado. Trate `sub` como identidade estável do usuário no contexto do pool, não como campo editável do cliente. Documente política de retenção e remoção de contas/dados.

## 23. Operação

Acompanhe erros de autenticação, tentativas de login, entrega de mensagens, indisponibilidade do domínio e falhas no authorizer por métricas/logs permitidos, minimizando dados pessoais e nunca registrando bearer token. Documente responsáveis por usuários, recuperação e incidentes. Em mudanças de pool, client, domínio ou autorização, valide ambiente de teste e redeploy REST API quando aplicável. Remoção de pool protegido requer primeiro desativar proteção; faça isso somente em ambiente descartável e com autorização operacional.

## 24. Checklist

- [x] Região `us-east-1` (ou região substituída de modo consistente) confirmada.
- [x] User Pool e política de atributos/senha verificados.
- [x] MFA e recuperação configurados conforme ambiente.
- [x] App client público criado sem client secret.
- [x] Authorization Code e PKCE S256 usados.
- [x] Callback Postman exato e domínio Cognito configurados.
- [x] Usuário de teste confirmado e grupo opcional validado.
- [x] API Gateway é REST API com `COGNITO_USER_POOLS` authorizer.
- [x] Sem scopes usa ID token; com scopes usa access token.
- [x] Stage foi implantado após mudanças.
- [x] Lambda lê `sub` de `event.requestContext.authorizer.claims` e nunca confia em `userId` do request.
- [x] Ownership e isolamento entre usuários foram testados.
- [x] DynamoDB continua usando `Records` (`userId`, `itemId`) e serialização trata `Decimal`.
- [x] Tokens e credenciais não aparecem em logs, arquivos versionados ou evidências.

## 25. Referências oficiais

1. [Amazon Cognito — Using PKCE in authorization code grants]
<br>(https://docs.aws.amazon.com/cognito/latest/developerguide/using-pkce-in-authorization-code.html)
<br>

2. [Amazon Cognito — App clients]
<br>(https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-settings-client-apps.html)
<br>

3. [Amazon Cognito — Managed login]
<br>(https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-managed-login.html)
<br>

4. [Amazon Cognito — Authorization endpoint]
<br>(https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html)
<br>

5. [Amazon Cognito — MFA em User Pools]
<br>(https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-settings-mfa.html)
<br>

6. [API Gateway — Integrate a REST API with an Amazon Cognito user pool]
<br>(https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-enable-cognito-user-pool.html)
<br>

7. [AWS CLI — create-user-pool]
<br>(https://docs.aws.amazon.com/cli/latest/reference/cognito-idp/create-user-pool.html)
<br>

8. [AWS CLI — create-user-pool-client]
<br>(https://docs.aws.amazon.com/cli/latest/reference/cognito-idp/create-user-pool-client.html)
<br>

9. [AWS CLI — create-user-pool-domain]
<br>(https://docs.aws.amazon.com/cli/latest/reference/cognito-idp/create-user-pool-domain.html)
<br>

10. [AWS Lambda — runtimes]
<br>(https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html)
<br>

11. [Postman — OAuth 2.0 authentication]
<br>(https://learning.postman.com/docs/sending-requests/authorization/oauth-20/)
<br>

12. [Postman — Configure authorization]
<br>(https://learning.postman.com/docs/sending-requests/authorization/authorization/)
<br>

Consulte a documentação e console atuais antes de implantação, em especial para runtimes suportados, branding, MFA, limites, entrega de mensagens e opções da interface Postman, que podem mudar.

## 26. Conclusão

Com o User Pool, domínio e app client público configurados, Postman pode autenticar pelo Authorization Code com PKCE sem client secret. A REST API valida o token por seu autorizador Cognito tradicional e entrega claims validadas à Lambda proxy. A segurança dos registros depende ainda da Lambda: ela deve usar `sub` como `userId` e impor ownership em cada acesso à tabela `Records`.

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
