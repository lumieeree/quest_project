from sqlalchemy import Column, Integer, String, Boolean, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, index=True)
    password_hash = Column(String, nullable=True)
    group_name = Column(String, nullable=True)
    role = Column(String, default="student")

    progresses = relationship("UserProgress", back_populates="user")


class Theme(Base):
    __tablename__ = "themes"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False, unique=True)
    description = Column(String, nullable=True)

    scenarios = relationship("Scenario", back_populates="theme", cascade="all, delete-orphan")


class Scenario(Base):
    __tablename__ = "scenarios"

    id = Column(Integer, primary_key=True, index=True)
    theme_id = Column(Integer, ForeignKey("themes.id"), nullable=True)
    title = Column(String, nullable=False)
    description = Column(String)
    cover_image = Column(String)

    difficulty = Column(String, default="Средняя")
    character_role = Column(String, nullable=True)
    year = Column(String, nullable=True)

    theme = relationship("Theme", back_populates="scenarios")
    nodes = relationship("Node", back_populates="scenario", cascade="all, delete-orphan")
    progresses = relationship("UserProgress", back_populates="scenario")


class Node(Base):
    __tablename__ = "nodes"

    id = Column(Integer, primary_key=True, index=True)
    scenario_id = Column(Integer, ForeignKey("scenarios.id"))
    text = Column(String, nullable=False)
    image_url = Column(String, nullable=True)
    historical_note = Column(String, nullable=True)
    is_final = Column(Boolean, default=False)

    final_outcome_text = Column(String, nullable=True)
    final_outcome_type = Column(String, nullable=True)

    pos_x = Column(Integer, default=100)
    pos_y = Column(Integer, default=100)

    scenario = relationship("Scenario", back_populates="nodes")
    choices = relationship("Choice", back_populates="node", cascade="all, delete-orphan")


class Choice(Base):
    __tablename__ = "choices"

    id = Column(Integer, primary_key=True, index=True)
    node_id = Column(Integer, ForeignKey("nodes.id"))
    choice_text = Column(String, nullable=False)
    next_node_id = Column(Integer, nullable=False)

    node = relationship("Node", back_populates="choices")


class UserProgress(Base):
    __tablename__ = "user_progress"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    scenario_id = Column(Integer, ForeignKey("scenarios.id"))
    current_node_id = Column(Integer, ForeignKey("nodes.id"))

    completed = Column(Boolean, default=False)
    final_outcome = Column(String, nullable=True)
    final_status = Column(String, nullable=True)
    attempts_count = Column(Integer, default=1)  # Количество попыток прохождения
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), server_default=func.now())

    user = relationship("User", back_populates="progresses")
    scenario = relationship("Scenario", back_populates="progresses")