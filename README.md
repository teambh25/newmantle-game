## Setup
```
# create environment file
cp .env.example .env
vi .env

# start containers
sudo docker-compose up -d
```

## Test / Formatter
```
# run tests (pytest)
docker compose -f docker-compose.test.yml run --rm fastapi-test

# code style check & auto-fix (Ruff)
ruff check fastapi --fix && ruff format fastapi
```

Testing rules: [fastapi/tests/README.md](fastapi/tests/README.md)
