# API REST Serverless na AWS com Amazon Cognito

Manual técnico em português brasileiro para projetar, implementar, testar, proteger e operar uma API CRUD de registros usando Amazon Cognito, Amazon API Gateway **REST API**, AWS Lambda Python, Amazon DynamoDB e Postman. Os exemplos são material de laboratório e requerem revisão antes de produção.

## Arquitetura e contrato

```mermaid
flowchart LR
  C[Cliente ou Postman] -->|HTTPS / OAuth 2.0| U[Amazon Cognito User Pool]
  U -->|JWT| C
  C -->|Authorization: Bearer| A[API Gateway REST API]
  A -->|Cognito User Pools authorizer| A
  A -->|Lambda proxy + claims validadas| L[Lambda RecordsApiFunction]
  L -->|PK userId = claim sub| D[(DynamoDB Records)]
  L -->|status + JSON| A
  A --> C
```

Veja também [o diagrama Mermaid fonte](diagramas/arquitetura-geral.mmd). O projeto usa tabela `Records` com chave composta string `userId`/`itemId`, função `RecordsApiFunction` e rotas `GET/POST /records`, `GET/PUT/DELETE /records/{id}`. O proprietário é derivado somente da claim validada `sub`; nunca confie no `userId` enviado pelo cliente.

Para API Gateway REST, o autorizador Cognito User Pools tradicional é distinto do JWT authorizer de HTTP API. Nos métodos REST sem authorization scopes configurados, o authorizer espera ID token; com scopes OAuth, espera access token e verifica os scopes. A autorização de propriedade dos registros continua sendo responsabilidade da aplicação.

## Pré-requisitos

Conta AWS de laboratório, AWS CLI v2 e perfil seguro (preferencialmente IAM Identity Center), permissões IAM limitadas, região definida, Python 3, `pip`, `zip`, Postman e familiaridade básica com HTTP/JSON. Não use usuário root no cotidiano, nem inclua credenciais ou tokens reais nos arquivos. Confirme região, suporte atual do runtime Lambda e limites/custos antes de implantar.

## Ordem de estudo

Leia os capítulos em ordem. Os capítulos 1–5 apresentam fundamentos e ambiente; 6–10 implementam backend e API; 11–14 cobrem Cognito/autorização; 15 cobre Postman; 16–20 segurança, testes, observabilidade e operação; 21 integra o laboratório.

## Capítulos

01. [Fundamentos Serverless](01-fundamentos/01-fundamentos-serverless.md)
02. [Preparação do ambiente AWS](02-ambiente-aws/02-preparacao-ambiente-aws.md)
03. [DynamoDB: conceitos](03-dynamodb/03-amazon-dynamodb-conceitos.md)
04. [Criação da tabela DynamoDB](03-dynamodb/04-criacao-tabela-dynamodb.md)
05. [Lambda: fundamentos](04-lambda/05-aws-lambda-fundamentos.md)
06. [Desenvolvimento das funções Lambda](04-lambda/06-desenvolvimento-funcoes-lambda.md)
07. [Integração Lambda com DynamoDB](04-lambda/07-integracao-lambda-dynamodb.md)
08. [API Gateway: conceitos](05-api-gateway/08-api-gateway-conceitos.md)
09. [Criação da API REST](05-api-gateway/09-criacao-api-rest.md)
10. [Integração API Gateway e Lambda](05-api-gateway/10-integracao-api-gateway-lambda.md)
11. [Cognito: fundamentos](06-amazon-cognito/11-amazon-cognito-fundamentos.md)
12. [Configuração do Cognito](06-amazon-cognito/12-configuracao-amazon-cognito.md)
13. [Autorizador Cognito no REST API Gateway](06-amazon-cognito/13-autorizador-cognito-api-gateway.md)
14. [Integração Cognito, API e Lambda](06-amazon-cognito/14-integracao-cognito-api-lambda.md)
15. [Postman: configuração e testes](07-postman/15-postman-configuracao-testes.md)
16. [Segurança serverless](08-seguranca/16-seguranca-arquitetura-serverless.md)
17. [Testes e desempenho](09-testes/17-testes-validacao-desempenho.md)
18. [Monitoramento e observabilidade](10-monitoramento/18-monitoramento-observabilidade.md)
19. [Implantação, versionamento e CI/CD](11-devops/19-implantacao-versionamento-cicd.md)
20. [Administração e manutenção](12-administracao/20-administracao-manutencao.md)
21. [Projeto prático e troubleshooting](13-projeto-final/21-projeto-pratico-troubleshooting.md)

## Estrutura do projeto

```text
aws-serverless-api-cognito/
├── README.md
├── 01-fundamentos/
├── 02-ambiente-aws/
├── 03-dynamodb/
├── 04-lambda/
├── 05-api-gateway/
├── 06-amazon-cognito/
├── 07-postman/
├── 08-seguranca/
├── 09-testes/
├── 10-monitoramento/
├── 11-devops/
├── 12-administracao/
├── 13-projeto-final/
├── codigos/lambda/
├── postman/collections/
├── postman/environments/
└── diagramas/
```

## Tecnologias e artefatos

- AWS: Cognito User Pools, API Gateway REST API, Lambda e DynamoDB.
- Backend: Python, boto3 e integração Lambda proxy.
- Testes: Postman e `unittest`.
- Código: [`app.py`](codigos/lambda/app.py), [`test_app.py`](codigos/lambda/test_app.py), [`requirements.txt`](codigos/lambda/requirements.txt).
- Postman: [Collection](postman/collections/records-api.postman_collection.json) e [Environment](postman/environments/records-api.postman_environment.json). Configure a autenticação OAuth 2.0 Authorization Code + PKCE no Postman e guarde tokens somente em variáveis locais/secretas.
- Mermaid: [arquitetura-geral.mmd](diagramas/arquitetura-geral.mmd).

## Teste local do código

```bash
cd codigos/lambda
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
TABLE_NAME=Records python -m unittest -v
python -m py_compile app.py test_app.py
```

Testes unitários simulados não validam token Cognito, authorizer ou integração AWS real. Faça testes ponta a ponta em conta e stage isolados antes de produção.

## Referências oficiais

- [AWS Documentation](https://docs.aws.amazon.com/)
- [Amazon Cognito](https://docs.aws.amazon.com/cognito/)
- [Amazon API Gateway REST APIs](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-rest-api.html)
- [AWS Lambda](https://docs.aws.amazon.com/lambda/)
- [Amazon DynamoDB](https://docs.aws.amazon.com/dynamodb/)
- [AWS CLI](https://docs.aws.amazon.com/cli/)
- [AWS SAM](https://docs.aws.amazon.com/serverless-application-model/)
- [Boto3](https://boto3.amazonaws.com/v1/documentation/api/latest/index.html)
- [Postman Learning Center](https://learning.postman.com/)

> Os valores com `<...>` são placeholders. Recursos AWS podem gerar cobrança. Remova os recursos de laboratório seguindo o capítulo 21.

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
