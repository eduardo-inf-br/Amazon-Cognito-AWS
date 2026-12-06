"""CRUD de registros para API Gateway REST com integração Lambda proxy."""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

TABLE_NAME = os.getenv("TABLE_NAME", "")
ENDPOINT_URL = os.getenv("DYNAMODB_ENDPOINT") or None
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")

# Criados fora do handler para reutilização no ambiente de execução aquecido.
dynamodb = boto3.resource(
    "dynamodb", region_name=AWS_REGION, endpoint_url=ENDPOINT_URL
)
table = dynamodb.Table(TABLE_NAME) if TABLE_NAME else None

ALLOWED_FIELDS = {"title", "description", "status"}
MAX_BODY_BYTES = 256 * 1024
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def json_default(value: Any) -> Any:
    """Converte Decimal para JSON; inteiros permanecem inteiros."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    raise TypeError(f"Tipo não serializável: {type(value).__name__}")


def respond(status: int, payload: Any = None) -> dict[str, Any]:
    body = "" if status == 204 else json.dumps(
        payload if payload is not None else {},
        ensure_ascii=False,
        separators=(",", ":"),
        default=json_default,
    )
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
        },
        "body": body,
        "isBase64Encoded": False,
    }


def log_event(level: int, message: str, **fields: Any) -> None:
    """Uma linha JSON por evento; não registra tokens, corpo ou descrição."""
    record = {"message": message, **fields}
    logger.log(level, json.dumps(record, ensure_ascii=False, default=str))


def parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body")
    if raw is None or raw == "":
        raise ApiError(400, "INVALID_BODY", "O corpo JSON é obrigatório.")
    if not isinstance(raw, str):
        raise ApiError(400, "INVALID_BODY", "O corpo deve ser JSON em texto.")
    try:
        encoded = raw.encode("utf-8")
        if event.get("isBase64Encoded"):
            encoded = base64.b64decode(raw, validate=True)
        if len(encoded) > MAX_BODY_BYTES:
            raise ApiError(413, "PAYLOAD_TOO_LARGE", "Corpo excede o limite permitido.")
        value = json.loads(encoded.decode("utf-8"))
    except ApiError:
        raise
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        raise ApiError(400, "INVALID_JSON", "O corpo não contém JSON válido.") from None
    if not isinstance(value, dict):
        raise ApiError(400, "INVALID_BODY", "O corpo deve ser um objeto JSON.")
    unknown = set(value) - ALLOWED_FIELDS
    if unknown:
        raise ApiError(400, "UNKNOWN_FIELDS", "O corpo contém campos não permitidos.")
    return value


def validated_fields(body: dict[str, Any]) -> dict[str, Any]:
    title = body.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise ApiError(400, "INVALID_TITLE", "title é obrigatório e deve ter até 200 caracteres.")
    description = body.get("description", "")
    status = body.get("status", "open")
    if not isinstance(description, str) or len(description) > 4000:
        raise ApiError(400, "INVALID_DESCRIPTION", "description deve ser texto de até 4000 caracteres.")
    if not isinstance(status, str) or status not in {"open", "closed"}:
        raise ApiError(400, "INVALID_STATUS", "status deve ser open ou closed.")
    return {"title": title.strip(), "description": description, "status": status}


def authenticated_user(event: dict[str, Any]) -> str:
    """Claims validadas pelo Cognito authorizer tradicional de REST API."""
    context = event.get("requestContext") or {}
    authorizer = context.get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        # Defesa em profundidade: não aceite userId enviado pelo cliente.
        raise ApiError(401, "UNAUTHENTICATED", "Autenticação necessária.")
    return subject


def route_id(event: dict[str, Any]) -> str:
    params = event.get("pathParameters") or {}
    item_id = params.get("id")
    if not isinstance(item_id, str) or not ID_PATTERN.fullmatch(item_id):
        raise ApiError(400, "INVALID_ID", "O identificador informado é inválido.")
    return item_id


def item_response(item: dict[str, Any]) -> dict[str, Any]:
    # A chave interna userId não precisa ser exposta como dado do recurso.
    return {key: value for key, value in item.items() if key != "userId"}


def handle(event: dict[str, Any], request_id: str) -> dict[str, Any]:
    if table is None:
        raise RuntimeError("TABLE_NAME não configurada")

    user_id = authenticated_user(event)
    method = str(event.get("httpMethod", "")).upper()
    path = (event.get("path") or "").rstrip("/") or "/"
    item_route = path.startswith("/records/")

    if path == "/records" and method == "GET":
        result = table.query(
            KeyConditionExpression=Key("userId").eq(user_id)
        )
        # Este exemplo não pagina; não descarte silenciosamente resultados adicionais.
        if result.get("LastEvaluatedKey"):
            raise ApiError(400, "PAGINATION_REQUIRED", "Coleção extensa exige paginação.")
        return respond(200, {"items": [item_response(x) for x in result.get("Items", [])]})

    if path == "/records" and method == "POST":
        fields = validated_fields(parse_body(event))
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        item_id = str(uuid.uuid4())
        item = {
            "userId": user_id,
            "itemId": item_id,
            **fields,
            "createdAt": now,
            "updatedAt": now,
        }
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(userId) AND attribute_not_exists(itemId)",
        )
        log_event(logging.INFO, "record_created", requestId=request_id, itemId=item_id)
        return respond(201, item_response(item))

    if item_route:
        item_id = route_id(event)
        key = {"userId": user_id, "itemId": item_id}
        if method == "GET":
            result = table.get_item(Key=key, ConsistentRead=True)
            item = result.get("Item")
            if not item:
                raise ApiError(404, "NOT_FOUND", "Registro não encontrado.")
            return respond(200, item_response(item))

        if method == "PUT":
            fields = validated_fields(parse_body(event))
            now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            try:
                result = table.update_item(
                    Key=key,
                    UpdateExpression="SET #title=:title, #description=:description, #status=:status, updatedAt=:now",
                    ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
                    ExpressionAttributeNames={
                        "#title": "title", "#description": "description", "#status": "status"
                    },
                    ExpressionAttributeValues={
                        ":title": fields["title"], ":description": fields["description"],
                        ":status": fields["status"], ":now": now,
                    },
                    ReturnValues="ALL_NEW",
                )
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                    raise ApiError(404, "NOT_FOUND", "Registro não encontrado.") from None
                raise
            return respond(200, item_response(result["Attributes"]))

        if method == "DELETE":
            try:
                table.delete_item(
                    Key=key,
                    ConditionExpression="attribute_exists(userId) AND attribute_exists(itemId)",
                )
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                    raise ApiError(404, "NOT_FOUND", "Registro não encontrado.") from None
                raise
            log_event(logging.INFO, "record_deleted", requestId=request_id, itemId=item_id)
            return respond(204)

    raise ApiError(404, "ROUTE_NOT_FOUND", "Rota não encontrada.")


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    request_id = getattr(context, "aws_request_id", "local")
    try:
        response = handle(event, request_id)
        log_event(logging.INFO, "request_completed", requestId=request_id,
                  method=event.get("httpMethod"), statusCode=response["statusCode"])
        return response
    except ApiError as exc:
        log_event(logging.WARNING, "request_rejected", requestId=request_id,
                  code=exc.code, statusCode=exc.status)
        return respond(exc.status, {"error": {"code": exc.code, "message": exc.message}})
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "Unknown")
        log_event(logging.ERROR, "dynamodb_error", requestId=request_id, errorCode=code)
        return respond(500, {"error": {"code": "INTERNAL_ERROR", "message": "Erro interno."}})
    except Exception:
        # Stack trace fica em CloudWatch; jamais ecoe detalhes internos ao consumidor.
        logger.exception(json.dumps({"message": "unhandled_exception", "requestId": request_id}))
        return respond(500, {"error": {"code": "INTERNAL_ERROR", "message": "Erro interno."}})
