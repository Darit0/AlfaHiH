from alembic import context

from app.infrastructure.persistence.models import Base, engine


def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(
            dialect_name=engine.dialect.name,
            target_metadata=Base.metadata,
            literal_binds=True,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
