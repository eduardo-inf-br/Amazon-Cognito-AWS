# 01 — Fundamentos de computação Serverless na AWS

## 1. Título e escopo

Este capítulo estabelece os conceitos e decisões arquiteturais que sustentam uma API REST Serverless chamada `records`. O objetivo é preparar o leitor para implementar, nos capítulos seguintes, uma API com Amazon Cognito User Pool, API Gateway REST API, AWS Lambda em Python, Amazon DynamoDB e Postman.

Convenções do manual: região de exemplo `us-east-1`; tabela `Records`; chave de partição string `userId`; chave de ordenação string `itemId`; índice secundário global opcional `status-index`; função `RecordsApiFunction`; rotas `/records` e `/records/{id}`. Qualquer identificador, token, domínio, ARN ou endpoint mostrado é placeholder conspícuo — não é credencial nem recurso real.

## 2. Objetivos de aprendizagem

Ao final, você deverá conseguir explicar o que Serverless significa na AWS, descrever o fluxo de uma requisição até o DynamoDB, entender elasticidade e alta disponibilidade sem tratá-las como garantias irrestritas, identificar as principais categorias de custo e separar responsabilidades AWS/cliente. Também deverá reconhecer a autenticação feita pelo Cognito authorizer e a autorização de negócio que ainda precisa ocorrer na aplicação.

## 3. Pré-requisitos

É útil conhecer HTTP, JSON, métodos GET/POST/PUT/DELETE, conceitos básicos de autenticação/autorização e Python. Para a parte prática posterior, será necessária uma conta AWS autorizada, AWS CLI configurada com perfil de laboratório, acesso ao console, Postman e ferramentas para empacotar/deploy. Não coloque chaves AWS, tokens ou dados pessoais em exemplos, repositórios ou capturas de tela.

## 4. Introdução

Serverless não significa “sem servidores”. Significa que o provedor opera a infraestrutura subjacente e abstrai do cliente tarefas como provisionar e administrar máquinas para os serviços gerenciados escolhidos. A equipe continua responsável por código, dados, configurações, identidade, controles de acesso, observabilidade, limites e custos. A operação abstrata permite concentrar esforço no comportamento do produto, mas não elimina engenharia operacional.

Nesta API, o cliente envia uma solicitação HTTPS com token de usuário. API Gateway aplica o authorizer e encaminha a solicitação autorizada para `RecordsApiFunction`. A função valida e interpreta a operação, aplica autorização de domínio e lê ou grava itens em `Records`. Postman é cliente de teste; não faz parte do plano de dados de produção.

## 5. Conceitos Serverless e arquitetura orientada a serviços

Um serviço gerenciado expõe uma capacidade por uma interface definida, enquanto o provedor mantém parte significativa da infraestrutura. Em arquitetura orientada a serviços, componentes cooperam por interfaces e contratos explícitos. O API Gateway é a fronteira HTTP; Lambda concentra lógica de aplicação; DynamoDB persiste os registros; Cognito administra identidade e emite tokens. A separação facilita evolução independente, mas aumenta a importância de contratos, permissões e tratamento de falhas entre serviços.

Eventos e requisições são entradas para unidades de processamento. Uma invocação Lambda recebe um evento, executa o handler e retorna resposta. Ambientes de execução podem ser criados e reutilizados pelo serviço; não se deve depender de memória global para persistência, nem supor uma instância permanente. Operações críticas devem ser idempotentes quando retries ou repetição do cliente puderem ocorrer.

“Serverless” não quer dizer automaticamente microsserviços, custo zero, ausência de configuração, ausência de limites, execução infinita ou HA multi-região. É uma forma de consumir capacidade de computação e serviços gerenciados com mais abstração e elasticidade operacional.

## 6. Arquitetura de referência

```mermaid
flowchart LR
  C[Cliente / Postman] -->|HTTPS + Authorization: Bearer <TOKEN>| G[API Gateway REST API]
  G --> A[Cognito User Pools authorizer]
  A -->|claims autorizadas| L[Lambda RecordsApiFunction]
  L -->|GetItem / Query / PutItem / UpdateItem / DeleteItem| D[(DynamoDB Records)]
  L -->|logs e métricas| CW[Amazon CloudWatch]
  U[Amazon Cognito User Pool] -. emite tokens .-> C
```

Fluxo simplificado: (1) usuário autentica-se no Cognito e obtém token; (2) cliente chama `https://<API_ID>.execute-api.us-east-1.amazonaws.com/<STAGE>/records`; (3) API Gateway REST avalia o authorizer configurado no método; (4) em integração proxy, API Gateway entrega evento e contexto autorizado à Lambda; (5) Lambda obtém `sub` das claims, valida a entrada e aplica as regras de ownership; (6) a função acessa DynamoDB usando sua role de execução; (7) Lambda retorna status, headers e corpo no formato de proxy REST.

As rotas semânticas do projeto são `GET /records`, `POST /records`, `GET /records/{id}`, `PUT /records/{id}` e `DELETE /records/{id}`. O segmento `{id}` corresponde a `itemId` no contrato da API. A distribuição de métodos, filtros e respostas será definida na implementação. A chave composta é `(userId, itemId)`: não se consulta por `itemId` isoladamente com `GetItem` sem conhecer também a partition key.

## 7. Componentes e responsabilidades na arquitetura

**Amazon Cognito User Pool** autentica usuários e emite tokens. O authorizer Cognito `COGNITO_USER_POOLS` é configurado na REST API e nos métodos protegidos. Sem authorization scopes no método, API Gateway interpreta o token como ID token e valida identidade. Com scopes OAuth configurados, interpreta como access token e compara os scopes do token com os scopes exigidos pelo método. O token é enviado no header `Authorization`; use token apropriado ao fluxo e ao método.

Esse authorizer de REST API não deve ser confundido com o JWT authorizer próprio de API Gateway HTTP APIs. São tipos de API e configuração diferentes. Para este manual, o contrato é REST API com Cognito User Pools authorizer tradicional.

**API Gateway REST API** publica recursos/métodos, verifica autorização configurada, aplica controles de API e integra com Lambda. Deploy de REST API publica alterações em um stage; salvar alterações no console não significa que o stage já as recebeu.

**AWS Lambda** executa lógica sob demanda. `RecordsApiFunction` usa uma execution role IAM restrita para acessar a tabela necessária e escrever logs. Lambda não deve receber permissões administrativas ou aceitar `userId` do cliente como identidade.

**Amazon DynamoDB** guarda itens identificados pela partition key e sort key. Para registros isolados de um usuário, a chave composta pode possibilitar consultas por `userId` sem varrer todos os usuários. Consultas por status podem motivar o GSI opcional `status-index`, mas índice precisa ser justificado por padrão de acesso e seu custo/consistência examinados.

**Postman** permite compor chamadas, headers, corpo e parâmetros e inspecionar respostas. Em laboratório, use variáveis de ambiente locais, nunca exporte tokens ou segredos para coleções compartilhadas.

## 8. Requisitos funcionais e não funcionais

Requisitos funcionais iniciais: criar, listar, obter, atualizar e excluir os registros próprios do usuário. Um item conceitual pode conter `userId`, `itemId`, `status`, `title` e timestamps, mas o schema definitivo deve ser especificado pelo projeto. A API deve rejeitar entradas malformadas e retornar códigos HTTP coerentes.

Requisitos de segurança: toda chamada protegida deve apresentar token válido; o `userId` de negócio deve ser extraído exclusivamente de `event.requestContext.authorizer.claims.sub`, após validação do authorizer. Nunca confiar em `userId` fornecido no path, query string ou body. Ao obter, alterar ou excluir, a Lambda deve usar a identidade validada e verificar ownership, por exemplo incluindo simultaneamente `userId` e `itemId` na chave do DynamoDB.

Requisitos operacionais a definir antes de produção: metas de latência, disponibilidade, volume e crescimento; retenção e recuperação de dados; limites e alertas de custo; política de logs e dados sensíveis; estratégia de deploy/rollback; limites de concorrência e capacidade; requisitos regulatórios. A escolha de serviço não substitui esses requisitos.

## 9. Preparação do ambiente

Para laboratório, escolha uma conta isolada e uma região única (`us-east-1` neste exemplo), defina um orçamento/alerta, use nomes identificáveis e evite dados reais. Confirme credenciais e região ativa antes de criar recursos. Os nomes não representam recursos existentes.

Para produção, use contas e ambientes separados, controle de mudanças, revisão de IAM, gestão de segredos, logs e métricas, backup/recuperação testados, quotas planejadas, políticas de retenção e análise de custo. Não reutilize tokens ou recursos do laboratório. O desenho de rede, residência de dados e controles adicionais deve atender às regras da organização.

## 10. Instalação e ferramentas

Neste capítulo conceitual não há instalação de aplicação ou criação de recursos. A implementação posterior poderá usar AWS CLI, Python, SDK boto3, Postman e ferramentas de empacotamento. Instale ferramentas por canais oficiais, use versões suportadas e valide a identidade/perfil AWS antes de executar comandos que alterem recursos.

Python 3.12 é uma opção de runtime a considerar somente se ainda estiver suportada e disponível para a conta/região no momento do deploy. A tabela oficial de runtimes e as datas de descontinuação mudam; confirme o identificador `python3.12` e seu status antes de iniciar um projeto, e planeje atualização do runtime. Inclua dependências usadas pelo código no pacote ou layer quando apropriado; não dependa silenciosamente da versão do SDK incluída no runtime.

## 11. Configuração conceitual

Configuração é composta por recursos, integração, autorização, role IAM e observabilidade. Para Cognito, é necessário um User Pool, app client compatível com o fluxo de autenticação, authorizer vinculado ao pool e métodos REST associados a ele. Para API Gateway, crie métodos e integração proxy Lambda, habilite o authorizer onde for requerido e publique em stage.

A Lambda precisa de role de execução que permita somente as ações DynamoDB necessárias sobre `Records` (e sobre o índice quando necessário), além das permissões de escrita de logs. A política de confiança da role permite que o serviço Lambda assuma a role. Configure o nome da tabela por variável de ambiente ou mecanismo de configuração apropriado, evitando codificar endpoints/IDs de ambiente no código.

## 12. Parametrização e decisões de dados

Tabela `Records`: `userId` é partition key do tipo String; `itemId` é sort key do tipo String. Um `GetItem` requer ambas. Um `Query` por `userId` recupera os registros daquela partição; paginação precisa ser tratada porque respostas podem ter `LastEvaluatedKey`. Não use `Scan` como estratégia habitual de listagem em escala: pode ler muitos itens e aumentar latência/custo.

O GSI opcional `status-index` só deve existir se uma consulta por status fizer parte dos requisitos. Especifique suas chaves (por exemplo, partition key `status` e sort key adicional adequada) de modo compatível com a consulta e avalie distribuição de valores, projeção, replicação de gravações e cobrança. O nome do índice isoladamente não define seu schema.

DynamoDB representa números do SDK Python frequentemente como `Decimal`. O serializador JSON padrão do Python não serializa `Decimal` automaticamente. Defina conversão deliberada e sem perda inesperada — por exemplo, Decimal integral para inteiro e Decimal fracionário para representação numérica compatível, ou string se o contrato exigir precisão textual. Não use `default=str` sem decidir que números devem virar strings no JSON.

## 13. Exemplos de contrato e fluxo

Exemplo de criação (valores ilustrativos): `POST /records`, header `Authorization: Bearer <COGNITO_ID_TOKEN_PLACEHOLDER>`, `Content-Type: application/json`, body `{"itemId":"<ITEM_ID_PLACEHOLDER>","title":"Exemplo","status":"open"}`. Não envie `userId` no body; mesmo que enviado por cliente malicioso, a Lambda deve ignorá-lo para identidade e construir a chave com `sub` validado.

Exemplo de leitura: `GET /records/<ITEM_ID_PLACEHOLDER>`. O backend obtém `sub` das claims e consulta a chave composta `(sub, itemId)`. Se o item não pertencer ao usuário, a API não deve revelar informação de outro usuário. A política para inexistente versus não autorizado deve ser consistente e documentada.

Exemplo de chamada Postman: URL `https://<API_ID_PLACEHOLDER>.execute-api.us-east-1.amazonaws.com/<STAGE_PLACEHOLDER>/records`; no separador Authorization escolha Bearer Token e use `<COGNITO_TOKEN_PLACEHOLDER>` apenas como marcador substituído localmente. O token real não deve ser incluído no arquivo deste manual.

## 14. CLI e implementação operacional

Não aplicável como roteiro de criação neste capítulo: a seção trata de fundamentos, não de provisionar a API. Comandos de criação de User Pool, tabela, role, função, authorizer e deploy exigem parâmetros dependentes do ambiente, políticas IAM e configuração de métodos; serão apresentados junto à implementação para evitar comandos parcialmente executáveis ou concessões excessivas.

Antes de executar qualquer CLI nos próximos capítulos, confirme: `aws sts get-caller-identity --profile <PERFIL_DE_LABORATORIO>` (identifica a conta/usuário em uso) e `aws configure get region --profile <PERFIL_DE_LABORATORIO>` (confere região configurada). O placeholder deve ser substituído por perfil já configurado. Resultado esperado: identidade da conta pretendida e região `us-east-1`. Se houver erro de credenciais, configure/atualize o perfil por procedimento seguro; se a região estiver vazia ou incorreta, defina-a explicitamente. Não imprima nem compartilhe credenciais. Esses comandos são somente leitura e não criam recursos.

## 15. Código e formato de evento

Não aplicável como código de handler neste capítulo. Na implementação, para integração proxy REST, o evento inclui método, path, parâmetros, body e `requestContext`. Com Cognito authorizer REST, claims estão disponíveis na integração proxy em `event.requestContext.authorizer.claims`. A aplicação extrai `sub` desse contexto validado e trata ausência como falha de autorização/entrada segura; não deve procurar identidade em body ou query como fallback.

A resposta Lambda para integração proxy REST deve seguir o formato esperado por API Gateway: statusCode, headers opcionais, body serializado como string e, quando aplicável, `isBase64Encoded`. Exceções não tratadas podem gerar erro de integração em vez de resposta de domínio. Trate erros deliberadamente, evitando incluir stack trace ou dados internos na resposta pública.

## 16. Console AWS

Não aplicável como tutorial de cliques nesta visão geral. Na configuração real, os pontos de inspeção são: Cognito User Pool e app client; API Gateway REST API, authorizer e configuração de cada método; stage implantado; função Lambda, runtime, role e variáveis; tabela e chaves no DynamoDB; métricas/logs no CloudWatch. Mudanças em métodos/authorizer de REST API exigem deploy/redeploy para refletirem no stage.

Em laboratório, valide cada recurso depois da criação. Em produção, console não deve ser a única fonte de configuração: mantenha infraestrutura reproduzível como código, revisão e trilha de mudanças.

## 17. Integrações e contratos

A integração síncrona HTTP é simples de depurar, mas acopla o tempo de resposta ao caminho API Gateway–Lambda–DynamoDB. Defina timeout, payload e códigos de erro coerentes. Para este caso não é necessário introduzir fila ou orquestrador sem requisito; processamento assíncrono é outra decisão arquitetural.

A integração proxy repassa detalhes do request para Lambda e deixa o handler interpretar path/body/headers e produzir resposta no contrato documentado. API Gateway não transforma automaticamente o domínio da aplicação. Alterações de contrato devem preservar compatibilidade ou ser versionadas. Não confunda API Gateway REST API com HTTP API: recursos, autorização, capacidades e precificação não são idênticos.

## 18. Segurança e responsabilidade compartilhada

O modelo AWS distingue segurança “da nuvem”, pela qual AWS protege infraestrutura física e componentes que operam os serviços, e segurança “na nuvem”, configurada pelo cliente de acordo com os serviços usados. No cenário gerenciado, AWS opera partes da infraestrutura de Lambda e DynamoDB, mas o cliente ainda protege os dados, escolhe permissões, configura identidades, protege o código e monitora o uso. A divisão exata varia conforme serviço e arquitetura.

Autenticação não equivale a autorização de negócio. O Cognito authorizer confirma token e identidade segundo o método; a Lambda continua aplicando ownership e regras como “usuário só lê seus próprios registros”. `userId` deriva exclusivamente da claim `sub` validada pelo API Gateway. Não confie em `userId` do cliente nem em cabeçalhos arbitrários. Restrinja IAM com menor privilégio, habilite HTTPS, proteja tokens, valide entrada, limite payload e evite registrar tokens, dados sensíveis ou corpos completos sem necessidade.

REST Cognito authorizer: sem scopes no método, API Gateway usa ID token; com scopes, usa access token para comparar scopes declarados. O `sub` deve ser obtido do evento autorizado. O HTTP API JWT authorizer tem configuração/evento próprios e não é substituto implícito nesta arquitetura.

## 19. Testes

No laboratório, cubra pelo menos: chamada sem token; token inválido/expirado; usuário autenticado criando item; listagem apenas dos itens próprios; leitura de item próprio; tentativa de acessar item de outro usuário; body que tenta forjar `userId`; ID inexistente; JSON inválido; falha de backend; paginação e Decimal, se usados. Faça testes negativos com duas identidades de laboratório distintas.

Postman pode guardar URL de base como `{{baseUrl}}` e token local como variável não compartilhada. Verifique status, headers, corpo e comportamento real após deployment. Não marque teste como aprovação só porque o console “Test” do authorizer aceitou um token; teste o método implantado e o fluxo de ownership na Lambda.

## 20. Validação e critérios de aceite

Validação mínima: o endpoint está no stage esperado; chamadas sem token recebem rejeição; token válido alcança Lambda; resposta segue contrato HTTP; nenhum usuário lê/edita/exclui registro alheio; item gravado tem `userId` igual à claim `sub`; logs permitem correlacionar falhas sem vazar segredos; role não excede operações necessárias. Compare a tabela e o evento com o contrato da aplicação.

No laboratório, teste custo e limites com volumes pequenos e limpe recursos ao concluir, preservando apenas o que for necessário. Antes de produção, faça revisão independente de threat model, IAM, quotas, concorrência, backups, recuperação, limites de custo, monitoramento e rollback.

## 21. Escalabilidade, disponibilidade e troubleshooting

Lambda escala para atender invocações concorrentes, mas quotas de concorrência, limites regionais, downstreams e configuração podem restringir picos. Escala não significa capacidade infinita nem ausência de cold starts, throttling ou limites. Defina concorrência, acompanhe métricas e dimensione dependências. DynamoDB on-demand remove planejamento de capacidade provisionada e adapta throughput automaticamente, mas ainda tem quotas, limites e características de ramp-up; picos abruptos além do padrão podem sofrer throttling. Considere limites máximos de throughput para controlar gasto quando apropriado.

DynamoDB replica dados entre três AZs da região e oferece resiliência regional; isso não equivale a recuperação automática para outra região. Continuidade multi-região requer projeto deliberado, como global tables e procedimentos testados. Backup e point-in-time recovery protegem contra certos erros operacionais, mas devem ser habilitados/planejados conforme necessidade e testados.

Problemas comuns: `401 Unauthorized` costuma apontar token ausente/inválido, token errado para o método ou scopes ausentes; confira authorizer e se método exige scopes. `403` pode decorrer de autorização/escopo ou política; compare tipo de token e requisito. Alteração ausente no endpoint geralmente indica stage não redeployado. `502`/erro de integração pode indicar formato de resposta Lambda inválido ou exceção. `AccessDeniedException` no DynamoDB aponta role/policy/ARN/região. `ResourceNotFoundException` aponta tabela/índice/região/nome incorreto. Throttling pede investigação de quotas, padrão de tráfego e capacidade, não retries ilimitados. Registro não encontrado entre usuários pode significar ownership corretamente aplicado; não remova a condição de chave para “corrigir”.

## 22. Boas práticas de desenho

Escolha serviços pelo perfil do workload, não pelo rótulo Serverless. Faça a modelagem DynamoDB a partir de padrões de acesso; comece simples e só adicione GSI quando houver consulta necessária. Mantenha contratos HTTP explícitos, validação de entrada e respostas consistentes. Use chaves compostas para isolar dados por usuário. Instrumente latência e erros por camada. Faça alterações pequenas e implantáveis; automatize infraestrutura e testes. Avalie custo total de API Gateway, Lambda, DynamoDB, CloudWatch, tráfego e recursos auxiliares.

## 23. Operação e custo

A cobrança depende dos serviços e modos escolhidos. Lambda Event Functions é cobrada principalmente por requisições e duração/recursos alocados, com detalhes de arquitetura e região. API Gateway cobra chamadas e transferência de dados, e recursos opcionais podem adicionar valores. DynamoDB on-demand cobra leituras/escritas por unidades de solicitação e armazenamento; GSIs, backups, restauração, transferência e recursos adicionais podem alterar a conta. Cognito e CloudWatch também têm modelos e componentes de preço próprios. Consulte calculadora e páginas atuais na região de destino; não use números deste capítulo como orçamento.

Elasticidade pode reduzir capacidade ociosa, mas também acelerar consumo durante picos, loops ou abuso. Configure alertas, monitore erros e volumes, use controles de acesso e considere limites máximos de throughput do DynamoDB. Os mecanismos de alerta/budget notificam, mas não devem ser tratados como limite rígido de gasto. Registre decisões e revise faturamento real após o laboratório.

Em produção, observe métricas de API Gateway, Lambda e DynamoDB, logs estruturados e alarmes acionáveis. Use IDs de correlação sem expor tokens. Tenha processo de resposta a incidentes, rotação de credenciais, correção de dependências, backup e recuperação testada, revisão de runtime e plano de rollback.

## 24. Checklist do capítulo

- [x] Arquitetura REST API, Cognito User Pool, Lambda e DynamoDB está clara.
- [x] Região `us-east-1` é apenas convenção de exemplo; ambiente foi conferido.
- [x] `Records` tem partition key string `userId` e sort key string `itemId`.
- [x] `status-index` é opcional e só será criado por padrão de acesso definido.
- [x] Rotas `/records` e `/records/{id}` têm contratos/métodos especificados.
- [x] `RecordsApiFunction` recebe `sub` por `event.requestContext.authorizer.claims`.
- [x] `userId` jamais é aceito como identidade a partir do request.
- [x] Cognito authorizer REST usa ID token sem scopes e access token com scopes conforme configuração.
- [x] HTTP API JWT authorizer não foi confundido com REST Cognito authorizer.
- [x] Conversão de `Decimal` para JSON foi planejada.
- [x] Runtime Python 3.12 será confirmado na tabela atual de runtimes antes do deploy.
- [x] IAM, monitoramento, limites, custo e recuperação serão revisados para produção.

## 25. Referências oficiais

As páginas a seguir são documentação oficial AWS ou Postman. Reconsulte runtimes, quotas e preços no momento da implementação, pois podem mudar.

[1] "Controlar acesso a REST APIs usando Cognito User Pools"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-integrate-with-cognito.html
<br>

[2] "Integrar REST API com Cognito User Pool"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-enable-cognito-user-pool.html
<br>

[3] "Integrações proxy Lambda no API Gateway"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-lambda-proxy-integrations.html
<br>

[4] "JWT authorizers para HTTP APIs"
<br>https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html
<br>

[5] "Runtimes do AWS Lambda"
<br>https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html
<br>

[6] "Modo de capacidade on-demand do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/on-demand-capacity-mode.html
<br>

[7] "Resiliência e recuperação de desastres no DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/disaster-recovery-resiliency.html
<br>

[8] "Modelo de responsabilidade compartilhada da AWS"
<br>https://aws.amazon.com/compliance/shared-responsibility-model/
<br>

[9] "Preços do AWS Lambda"
<br>https://aws.amazon.com/lambda/pricing/
<br>

[10] "Preços do Amazon API Gateway"
<br>https://aws.amazon.com/api-gateway/pricing/
<br>

[11] "Enviar requisições de API e obter respostas no Postman"
<br>https://learning.postman.com/docs/sending-requests/requests/
<br>

[12] "Tipos de dados e uso da API do DynamoDB"
<br>https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Programming.LowLevelAPI.html
<br>

## 26. Conclusão

A arquitetura serverless descrita reduz a administração direta de infraestrutura, mas transfere o foco da operação de servidores para desenho de serviço, contratos, identidade, permissões, dados, observabilidade, limites e custo. API Gateway e Cognito fazem a autenticação do método; a Lambda continua responsável por autorização de negócio e ownership usando `sub` validado. Com essas fronteiras e convenções estabelecidas, os capítulos seguintes podem implementar a API `records` de forma incremental, segura e verificável.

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
