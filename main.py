import os
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from database import get_db, engine, Base
import models
from auth import (
    COOKIE_NAME,
    hash_password,
    verify_password,
    create_session_token,
    get_current_user,
    require_teacher_or_admin,
)

Base.metadata.create_all(bind=engine)

app = FastAPI(title="History Quest Platform")
BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
TEACHER_PIN = "1234"
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "images")
os.makedirs(UPLOAD_DIR, exist_ok=True)


@app.post("/api/upload-image", response_class=JSONResponse)
async def upload_image(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    _, redirect = require_teacher_or_admin(request, db)
    if redirect and request.cookies.get("teacher_access") != "granted":
        return JSONResponse(status_code=403, content={"detail": "Доступ запрещён"})

    if not file.content_type or not file.content_type.startswith("image/"):
        return JSONResponse(status_code=400, content={"detail": "Необходимо загрузить изображение"})
    safe_name = file.filename.replace(" ", "_")
    file_path = os.path.join(UPLOAD_DIR, safe_name)
    with open(file_path, "wb") as buffer:
        content = await file.read()
        buffer.write(content)
    return {"url": f"/static/images/{safe_name}"}


@app.get("/", response_class=HTMLResponse)
def index_page(request: Request, error: str = None, db: Session = Depends(get_db)):
    current_user = get_current_user(request, db)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"error": error, "current_user": current_user},
    )


@app.post("/register")
def register_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    group_name: str = Form(default=""),
    db: Session = Depends(get_db),
):
    clean_username = username.strip()
    clean_group = group_name.strip() or "Без группы"

    if len(clean_username) < 3 or len(password) < 4:
        return RedirectResponse(
            url="/?error=Логин должен быть не короче 3 символов, пароль — не короче 4",
            status_code=303,
        )

    existing = db.query(models.User).filter(models.User.username == clean_username).first()
    if existing:
        return RedirectResponse(
            url="/?error=Пользователь с таким логином уже существует",
            status_code=303,
        )

    new_user = models.User(
        username=clean_username,
        password_hash=hash_password(password),
        group_name=clean_group,
        role="student",
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    token = create_session_token(new_user.id, new_user.role)
    response = RedirectResponse(url=f"/scenarios/select?user_id={new_user.id}", status_code=303)
    response.set_cookie(key=COOKIE_NAME, value=token, httponly=True, samesite="lax", max_age=86400)
    return response


@app.post("/login")
def login_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    clean_username = username.strip()
    user = db.query(models.User).filter(models.User.username == clean_username).first()

    if not user or not verify_password(password, user.password_hash):
        return RedirectResponse(url="/?error=Неверный логин или пароль", status_code=303)

    token = create_session_token(user.id, user.role)
    if user.role in ("teacher", "admin"):
        target_url = "/teacher"
    else:
        target_url = f"/scenarios/select?user_id={user.id}"

    response = RedirectResponse(url=target_url, status_code=303)
    response.set_cookie(key=COOKIE_NAME, value=token, httponly=True, samesite="lax", max_age=86400)
    return response


@app.post("/login/student", response_class=HTMLResponse)
def student_login(
    request: Request,
    username: str = Form(...),
    group_name: str = Form(...),
    db: Session = Depends(get_db),
):
    clean_username = username.strip()
    clean_group = group_name.strip()

    user = (
        db.query(models.User)
        .filter(models.User.username == clean_username, models.User.group_name == clean_group)
        .first()
    )
    if not user:
        user = models.User(username=clean_username, group_name=clean_group, role="student")
        db.add(user)
        db.commit()
        db.refresh(user)

    themes = db.query(models.Theme).all()
    scenarios = db.query(models.Scenario).all()
    progresses = db.query(models.UserProgress).filter(models.UserProgress.user_id == user.id).all()
    prog_map = {p.scenario_id: p for p in progresses}

    token = create_session_token(user.id, user.role)
    response = templates.TemplateResponse(
        request=request,
        name="scenarios.html",
        context={
            "themes": themes,
            "scenarios": scenarios,
            "user": user,
            "current_user": user,
            "prog_map": prog_map,
        },
    )
    response.set_cookie(key=COOKIE_NAME, value=token, httponly=True, samesite="lax", max_age=86400)
    return response


@app.get("/scenarios/select", response_class=HTMLResponse)
def select_scenario_page(request: Request, user_id: int, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        return RedirectResponse(url="/", status_code=303)

    current_user = get_current_user(request, db)
    if current_user and current_user.id != user.id and current_user.role not in ("teacher", "admin"):
        return RedirectResponse(url="/?error=Доступ к чужому профилю запрещён", status_code=303)

    themes = db.query(models.Theme).all()
    scenarios = db.query(models.Scenario).all()
    progresses = db.query(models.UserProgress).filter(models.UserProgress.user_id == user.id).all()
    prog_map = {p.scenario_id: p for p in progresses}

    return templates.TemplateResponse(
        request=request,
        name="scenarios.html",
        context={
            "themes": themes,
            "scenarios": scenarios,
            "user": user,
            "current_user": current_user or user,
            "prog_map": prog_map,
        },
    )


@app.post("/login/teacher")
def teacher_login(pin: str = Form(...), db: Session = Depends(get_db)):
    if pin == TEACHER_PIN:
        teacher_user = db.query(models.User).filter(models.User.role.in_(("teacher", "admin"))).first()
        response = RedirectResponse(url="/teacher", status_code=303)
        response.set_cookie(key="teacher_access", value="granted", max_age=3600)
        if teacher_user:
            token = create_session_token(teacher_user.id, teacher_user.role)
            response.set_cookie(key=COOKIE_NAME, value=token, httponly=True, max_age=3600)
        return response
    return RedirectResponse(url="/?error=Неверный пароль преподавателя", status_code=303)


@app.get("/logout")
def logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie(key=COOKIE_NAME)
    response.delete_cookie(key="teacher_access")
    return response


@app.get("/play", response_class=HTMLResponse)
def play_start(
    request: Request,
    scenario_id: int,
    user_id: int,
    reset: int = 0,
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    first_node = db.query(models.Node).filter(models.Node.scenario_id == scenario_id).first()
    if not first_node:
        raise HTTPException(status_code=404, detail="Узлы сценария не найдены")

    progress = (
        db.query(models.UserProgress)
        .filter(models.UserProgress.user_id == user.id, models.UserProgress.scenario_id == scenario_id)
        .first()
    )

    if not progress:
        progress = models.UserProgress(
            user_id=user.id,
            scenario_id=scenario_id,
            current_node_id=first_node.id,
            completed=False,
            attempts_count=1,
        )
        db.add(progress)
        db.commit()
        db.refresh(progress)
    elif reset == 1 or progress.final_status == "Обновлён" or not progress.current_node_id:
        progress.current_node_id = first_node.id
        progress.completed = False
        progress.final_outcome = None
        progress.final_status = None
        if reset == 1:
            progress.attempts_count += 1
        db.commit()
        db.refresh(progress)

    node = db.query(models.Node).filter(models.Node.id == progress.current_node_id).first()
    choices = db.query(models.Choice).filter(models.Choice.node_id == node.id).all()

    return templates.TemplateResponse(
        request=request,
        name="game.html",
        context={
            "user": user,
            "current_user": get_current_user(request, db) or user,
            "scenario_id": scenario_id,
            "node": node,
            "choices": choices,
            "progress": progress,
        },
    )


@app.post("/play/choice")
def make_choice(
    request: Request,
    user_id: int = Form(...),
    choice_id: int = Form(...),
    db: Session = Depends(get_db),
):
    choice = db.query(models.Choice).filter(models.Choice.id == choice_id).first()
    if not choice:
        raise HTTPException(status_code=404, detail="Вариант не найден")
    progress = (
        db.query(models.UserProgress)
        .filter(models.UserProgress.user_id == user_id, models.UserProgress.scenario_id == choice.node.scenario_id)
        .first()
    )
    if not progress:
        raise HTTPException(status_code=404, detail="Прогресс не найден")

    next_node = db.query(models.Node).filter(models.Node.id == choice.next_node_id).first()
    progress.current_node_id = next_node.id
    if next_node.is_final:
        progress.completed = True
        progress.final_outcome = next_node.final_outcome_text
        progress.final_status = next_node.final_outcome_type
    db.commit()
    return RedirectResponse(url=f"/play?scenario_id={choice.node.scenario_id}&user_id={user_id}", status_code=303)


def _has_teacher_access(request: Request, db: Session) -> bool:
    if request.cookies.get("teacher_access") == "granted":
        return True
    _, redirect = require_teacher_or_admin(request, db)
    return redirect is None


@app.get("/teacher", response_class=HTMLResponse)
def teacher_panel(request: Request, db: Session = Depends(get_db)):
    if not _has_teacher_access(request, db):
        return RedirectResponse(url="/", status_code=303)

    scenarios = db.query(models.Scenario).all()
    themes = db.query(models.Theme).all()
    stats = db.query(models.UserProgress).all()

    formatted_stats = []
    for st in stats:
        status_with_attempt = st.final_status or "В процессе"
        if st.attempts_count and st.attempts_count > 1:
            status_with_attempt += f" (попытка №{st.attempts_count})"
        elif st.final_status:
            status_with_attempt += " (попытка №1)"

        formatted_stats.append({
            "student_name": st.user.username if st.user else "Неизвестно",
            "group_name": st.user.group_name if st.user else "—",
            "scenario": st.scenario.title if st.scenario else "—",
            "final_status": st.final_status or "В процессе",
            "status_display": status_with_attempt,
            "final_outcome": st.final_outcome or "Прохождение продолжается...",
            "updated_at": st.updated_at,
        })
    return templates.TemplateResponse(
        request=request,
        name="stats.html",
        context={
            "scenarios": scenarios,
            "themes": themes,
            "stats": formatted_stats,
            "current_user": get_current_user(request, db),
        },
    )


@app.post("/teacher/delete-scenario/{scenario_id}")
async def delete_scenario(request: Request, scenario_id: int, db: Session = Depends(get_db)):
    if not _has_teacher_access(request, db):
        return RedirectResponse(url="/", status_code=303)

    scenario = db.query(models.Scenario).filter(models.Scenario.id == scenario_id).first()
    if scenario:
        db.query(models.UserProgress).filter(models.UserProgress.scenario_id == scenario_id).delete()

        nodes = db.query(models.Node).filter(models.Node.scenario_id == scenario_id).all()
        for node in nodes:
            db.query(models.Choice).filter(models.Choice.node_id == node.id).delete()
        db.query(models.Node).filter(models.Node.scenario_id == scenario_id).delete()

        db.delete(scenario)
        db.commit()

    return RedirectResponse(url="/teacher", status_code=303)


@app.get("/teacher/create-scenario", response_class=HTMLResponse)
def create_scenario_page(request: Request, db: Session = Depends(get_db)):
    if not _has_teacher_access(request, db):
        return RedirectResponse(url="/", status_code=303)
    themes = db.query(models.Theme).all()
    return templates.TemplateResponse(
        request=request,
        name="create_scenario.html",
        context={"themes": themes, "current_user": get_current_user(request, db)},
    )


@app.post("/teacher/create-scenario")
async def create_scenario_submit(request: Request, db: Session = Depends(get_db)):
    if not _has_teacher_access(request, db):
        return RedirectResponse(url="/", status_code=303)
    form_data = await request.form()

    title = form_data.get("title")
    description = form_data.get("description")
    cover_image = form_data.get("cover_image")
    theme_id = form_data.get("theme_id")
    new_theme_title = form_data.get("new_theme_title")

    if new_theme_title and new_theme_title.strip():
        theme = models.Theme(title=new_theme_title.strip(), description="Пользовательская тема")
        db.add(theme)
        db.commit()
        db.refresh(theme)
        theme_id = theme.id

    difficulty = form_data.get("difficulty", "Средняя")
    character_role = form_data.get("character_role")
    year = form_data.get("year")

    new_scenario = models.Scenario(
        title=title,
        description=description,
        cover_image=cover_image,
        theme_id=int(theme_id) if theme_id else None,
        difficulty=difficulty,
        character_role=character_role,
        year=year,
    )
    db.add(new_scenario)
    db.commit()
    db.refresh(new_scenario)

    node_indices = set()
    for key in form_data.keys():
        if key.startswith("node_text_"):
            idx = int(key.replace("node_text_", ""))
            node_indices.add(idx)
    created_nodes = {}
    for idx in sorted(node_indices):
        text = form_data.get(f"node_text_{idx}")
        note = form_data.get(f"node_note_{idx}")
        image_url = form_data.get(f"node_image_{idx}")
        is_final = form_data.get(f"node_is_final_{idx}") == "true"
        outcome_text = form_data.get(f"node_outcome_text_{idx}")
        outcome_type = form_data.get(f"node_outcome_type_{idx}")
        pos_x = int(form_data.get(f"node_pos_x_{idx}", 100))
        pos_y = int(form_data.get(f"node_pos_y_{idx}", 100))
        node = models.Node(
            scenario_id=new_scenario.id,
            text=text,
            historical_note=note,
            image_url=image_url,
            is_final=is_final,
            final_outcome_text=outcome_text,
            final_outcome_type=outcome_type,
            pos_x=pos_x,
            pos_y=pos_y,
        )
        db.add(node)
        db.commit()
        db.refresh(node)
        created_nodes[idx] = node

    for idx in sorted(node_indices):
        current_node = created_nodes[idx]
        if current_node.is_final:
            continue
        choice_indices = set()
        prefix = f"node_{idx}_choice_text_"
        for key in form_data.keys():
            if key.startswith(prefix):
                c_idx = int(key.replace(prefix, ""))
                choice_indices.add(c_idx)
        for c_idx in sorted(choice_indices):
            c_text = form_data.get(f"node_{idx}_choice_text_{c_idx}")
            c_next_step = form_data.get(f"node_{idx}_choice_next_{c_idx}")
            if c_text and c_next_step is not None:
                target_idx = int(c_next_step) - 1
                target_node = created_nodes.get(target_idx)
                if target_node:
                    db.add(models.Choice(node_id=current_node.id, choice_text=c_text, next_node_id=target_node.id))
    db.commit()
    return RedirectResponse(url="/teacher", status_code=303)


@app.get("/teacher/edit-scenario/{scenario_id}", response_class=HTMLResponse)
def edit_scenario_page(request: Request, scenario_id: int, db: Session = Depends(get_db)):
    if not _has_teacher_access(request, db):
        return RedirectResponse(url="/", status_code=303)
    scenario = db.query(models.Scenario).filter(models.Scenario.id == scenario_id).first()
    themes = db.query(models.Theme).all()
    if not scenario:
        raise HTTPException(status_code=404, detail="Сценарий не найден")
    return templates.TemplateResponse(
        request=request,
        name="edit_scenario.html",
        context={
            "scenario": scenario,
            "themes": themes,
            "current_user": get_current_user(request, db),
        },
    )


@app.post("/api/scenario/{scenario_id}", response_class=JSONResponse)
async def update_scenario_api(request: Request, scenario_id: int, db: Session = Depends(get_db)):
    if not _has_teacher_access(request, db):
        return JSONResponse(status_code=403, content={"detail": "Доступ запрещён"})
    form_data = await request.form()
    scenario = db.query(models.Scenario).filter(models.Scenario.id == scenario_id).first()
    if not scenario:
        raise HTTPException(status_code=404, detail="Сценарий не найден")

    scenario.title = form_data.get("title")
    scenario.description = form_data.get("description")
    scenario.cover_image = form_data.get("cover_image")
    scenario.theme_id = int(form_data.get("theme_id")) if form_data.get("theme_id") else None
    scenario.difficulty = form_data.get("difficulty", "Средняя")
    scenario.character_role = form_data.get("character_role")
    scenario.year = form_data.get("year")

    user_progresses = db.query(models.UserProgress).filter(models.UserProgress.scenario_id == scenario_id).all()
    for up in user_progresses:
        up.current_node_id = None
        up.completed = False
        up.final_outcome = None
        up.final_status = "Обновлён"
    db.commit()

    for node in scenario.nodes:
        db.query(models.Choice).filter(models.Choice.node_id == node.id).delete()
    db.query(models.Node).filter(models.Node.scenario_id == scenario.id).delete()
    db.commit()

    node_indices = set()
    for key in form_data.keys():
        if key.startswith("node_text_"):
            idx = int(key.replace("node_text_", ""))
            node_indices.add(idx)
    created_nodes = {}
    for idx in sorted(node_indices):
        text = form_data.get(f"node_text_{idx}")
        note = form_data.get(f"node_note_{idx}")
        image_url = form_data.get(f"node_image_{idx}")
        is_final = form_data.get(f"node_is_final_{idx}") == "true"
        outcome_text = form_data.get(f"node_outcome_text_{idx}")
        outcome_type = form_data.get(f"node_outcome_type_{idx}")
        pos_x = int(form_data.get(f"node_pos_x_{idx}", 100))
        pos_y = int(form_data.get(f"node_pos_y_{idx}", 100))
        node = models.Node(
            scenario_id=scenario.id,
            text=text,
            historical_note=note,
            image_url=image_url,
            is_final=is_final,
            final_outcome_text=outcome_text,
            final_outcome_type=outcome_type,
            pos_x=pos_x,
            pos_y=pos_y,
        )
        db.add(node)
        db.commit()
        db.refresh(node)
        created_nodes[idx] = node

    for idx in sorted(node_indices):
        current_node = created_nodes[idx]
        if current_node.is_final:
            continue
        choice_indices = set()
        prefix = f"node_{idx}_choice_text_"
        for key in form_data.keys():
            if key.startswith(prefix):
                c_idx = int(key.replace(prefix, ""))
                choice_indices.add(c_idx)
        for c_idx in sorted(choice_indices):
            c_text = form_data.get(f"node_{idx}_choice_text_{c_idx}")
            c_next_step = form_data.get(f"node_{idx}_choice_next_{c_idx}")
            if c_text and c_next_step is not None:
                target_idx = int(c_next_step) - 1
                target_node = created_nodes.get(target_idx)
                if target_node:
                    db.add(models.Choice(node_id=current_node.id, choice_text=c_text, next_node_id=target_node.id))
    db.commit()
    return RedirectResponse(url="/teacher", status_code=303)