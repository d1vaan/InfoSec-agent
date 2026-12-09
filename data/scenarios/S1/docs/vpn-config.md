# Конфигурация шлюза удалённого доступа

Фрагмент конфигурации `asset:vpn-s1` от 05.03.2025.

## Параметры

    auth_method: ldap
    mfa: required
    mfa_provider: totp
    admin_group: vpn-admins
    session_timeout: 30m

    log_target: siem-s1
    log_events: auth, admin, error

Второй фактор обязателен для всех учётных записей шлюза. Выгрузка
конфигурации зарегистрирована как доказательство `ev:vpn-config-2025`.

Шлюз развёрнут на межсетевом экране `asset:fw-s1`.
