"""Same-origin, single user FastAPI application."""

import socket
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .export import serialize
from .models import ConvertRequest, ExportRequest, Provider, Record, Worksheet
from .pipeline import convert, recode
from .settings import ARCHIVE, PREVIEW, ROOT, Store

app = FastAPI(title="MTM Converter", version="1.0-RC1", docs_url=None, redoc_url=None)
state = Store()
HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}
if PREVIEW:
    HOSTS.update([PREVIEW, socket.gethostbyname(socket.gethostname())])


class Library(Record):
    rules: dict | None


class Defaults(Record):
    defaults: dict


@app.middleware("http")
async def protect(req: Request, call_next):
    if req.url.hostname not in HOSTS:
        return JSONResponse({"detail": "请求主机不受信任"}, 403)
    if req.method == "POST":
        origin = req.headers.get("Origin", "")
        if origin and urlsplit(origin).netloc not in {req.url.netloc, PREVIEW}:
            return JSONResponse({"detail": "请从本机工作区操作"}, 403)
        if req.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "不允许跨站修改"}, 403)
        if req.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            return JSONResponse({"detail": "请求须使用 application/json"}, 415)
        length = req.headers.get("content-length", "0")
        if not length.isdecimal() or int(length) > 32 * 1024 * 1024:
            return JSONResponse({"detail": "请求超过 32 MB，请分批处理"}, 413)
    response = await call_next(req)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self' https://chatgpt.com https://*.chatgpt.com https://*.chatgpt.site"
        if PREVIEW
        else "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'"
    )
    return response


@app.exception_handler(ValueError)
@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    if isinstance(exc, (RequestValidationError, ValidationError)):
        path = ".".join(map(str, exc.errors()[0]["loc"]))
        msg = f"输入字段 {path} 不符合格式或超出范围，请核对原始数据"
    elif isinstance(exc, UnicodeError):
        msg = "文本编码无效，请使用 UTF-8"
    else:
        msg = str(exc)
    return JSONResponse({"detail": msg}, 422)


@app.get("/")
async def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/download")
async def archive():
    if not ARCHIVE.is_file():
        return JSONResponse({"detail": "本地源文件位于启动目录内"}, 404)
    return FileResponse(ARCHIVE, filename=ARCHIVE.name, media_type="application/zip")


@app.get("/api/bootstrap")
async def bootstrap():
    return state.bootstrap()


@app.get("/api/rules")
async def rules():
    return state.rules


@app.post("/api/rules")
async def rules_update(req: Library):
    state.library(req.rules)
    return state.bootstrap()


@app.post("/api/defaults")
async def defaults(req: Defaults):
    state.default(req.defaults)
    return state.bootstrap()


@app.post("/api/model")
async def provider(req: Provider):
    state.provider(req)
    return state.bootstrap()


@app.post("/api/model/check")
async def ping():
    result = await convert(
        ConvertRequest(text="按下确认按钮。", mode="ai"),
        state.rules,
        state.defaults,
        state.conf,
        state.key,
    )
    return {
        "message": f"已收到 {state.conf.model} 的结构化响应，原文校验通过"
        if any(obs["verb"] for row in result["rows"] for obs in row["input"]["observations"])
        else "模型返回的动作未通过原文校验，请检查所选模型"
    }


@app.post("/api/convert")
async def run(req: ConvertRequest):
    return await convert(req, state.rules, state.defaults, state.conf, state.key)


@app.post("/api/recode")
async def revise(req: Worksheet):
    return recode(req, state.rules, state.defaults)


@app.post("/api/export")
async def download(req: ExportRequest):
    result = recode(req, state.rules, state.defaults)
    body = serialize(result, req.format, state.defaults)
    mime = "application/json" if req.format == "json" else "text/csv"
    return Response(
        body,
        media_type=mime,
        headers={"Content-Disposition": 'attachment; filename="mtm-actions.' + req.format + '"'},
    )


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
