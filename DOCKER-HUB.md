# Ragbot Docker Hub deployment

The Ragbot image contains the API, worker, dashboard, and widget. `compose.yaml` starts it with MySQL 9 and Ollama. MySQL data and Ollama models persist in named volumes. Document files live in `backend/data` next to the Compose file.

On this machine, `.env.docker` contains generated MySQL credentials and a connection to the existing PostgreSQL database. The first `init` run creates the schema and copies the existing rows. Later runs skip the copy. Its log prints the database name, MySQL application user, and password.

```bash
docker compose --env-file .env.docker up -d --build
docker compose --env-file .env.docker logs init
docker compose --env-file .env.docker ps
```

The dashboard is at `http://localhost:8080/` and the widget is at `http://localhost:8080/widget/`.

The application image is published as `amit026/ragbot:latest` on Docker Hub. For future updates, sign in with `docker login`, run `docker compose --env-file .env.docker build api`, and push with `docker push amit026/ragbot:latest`.

On another machine, copy `compose.yaml`, `.env.example` as `.env`, and an `.env.docker` containing the image name, `RAGBOT_MYSQL_ROOT_PASSWORD`, `RAGBOT_MYSQL_USER`, `RAGBOT_MYSQL_PASSWORD`, and `RAGBOT_ADMIN_PASSWORD`. Set application secrets in `.env`. Copy `backend/data` securely if you need the existing documents. If the old PostgreSQL database is reachable, set `RAGBOT_SEED_POSTGRES_URL` in `.env.docker` for the first run. Then run:

```bash
docker compose --env-file .env.docker pull
docker compose --env-file .env.docker up -d --no-build
docker compose --env-file .env.docker logs init
```

When a fresh database has no users, initialization creates `admin@ragbot.local` with `RAGBOT_ADMIN_PASSWORD` and prints the login details. Existing users remain intact. The public image excludes `.env`, database rows, and document files. Transfer private data separately. `docker compose --env-file .env.docker down` stops the stack while preserving its volumes. Avoid `down --volumes` unless deleting the database and downloaded models is intentional.
