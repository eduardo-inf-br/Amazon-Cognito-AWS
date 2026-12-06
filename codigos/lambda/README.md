# Código da Lambda RecordsApiFunction

O arquivo `app.py` é extraído do exemplo do capítulo 06. O contrato usa tabela `Records`, chaves `userId`/`itemId`, campos `title`, `description` e `status`; a identidade vem exclusivamente de `requestContext.authorizer.claims.sub`. Configure `TABLE_NAME=Records`.

Instalação e teste local:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
TABLE_NAME=Records python -m unittest -v
python -m py_compile app.py test_app.py
```

Os testes unitários simulam o DynamoDB. Eles não testam assinatura Cognito nem configuração real do API Gateway. O runtime de implantação deve ser confirmado na documentação AWS vigente.
