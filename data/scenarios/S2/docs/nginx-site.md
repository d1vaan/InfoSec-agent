# Фрагмент конфигурации nginx (публикация портала)

Выписка из конфигурации веб-сервера `asset:nginx-s2` на 02.04.2025.

```nginx
server {
    listen 443 ssl;
    server_name portal.example.invalid;

    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_certificate     /etc/nginx/tls/portal.crt;
    ssl_certificate_key /etc/nginx/tls/portal.key;

    access_log /var/log/nginx/access.log combined;
    error_log  /var/log/nginx/error.log warn;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

## Комментарии эксплуатации

Журналы `access.log` и `error_log` пишутся только в локальный каталог
`/var/log/nginx`. Передача журналов в SIEM не настроена, ротация выполняется
средствами logrotate, срок хранения — четырнадцать дней.

Модуль защиты веб-приложений (WAF) не подключён: в конфигурации нет ни
`modsecurity`, ни внешнего фильтра. Ограничение частоты запросов не настроено.

Приложение `asset:portal-s2` отвечает на локальном порту 8080 этого же узла,
поэтому балансировки между несколькими серверами нет. Версия nginx — 1.24,
обновление выполнялось в феврале 2025 года; сведения о регулярной проверке
уязвимостей в конфигурации не отражены.

База данных из nginx не адресуется: подключение к `asset:db-pdn-s2` выполняет
приложение. Требования к TLS для соединения с СУБД в конфигурации веб-сервера
не заданы.
