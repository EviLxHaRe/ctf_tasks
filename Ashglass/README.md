# Ashglass

В файле `.env` рядом с `compose.yaml` задайте флаг задания в переменной `FLAG`.

```sh
docker compose -p writeuparchive up -d --build
```

По умолчанию архив доступен на [localhost:5001](http://127.0.0.1:5001/).
Внешний порт можно изменить через `ARCHIVE_PORT` в `.env`.

## Подключение участников

Добавьте домен или IP сервера в `ALLOWED_HOSTS` в файле `.env`.

```dotenv
ALLOWED_HOSTS=localhost,127.0.0.1,ashglass.example.org
```

При использовании HTTPS за обратным прокси передавайте публичный заголовок
`Host` и добавьте в `.env`:

```dotenv
CSRF_TRUSTED_ORIGINS=https://ashglass.example.org
HTTPS_COOKIES=1
```

Замените `ashglass.example.org` на домен задания и повторите команду запуска.
