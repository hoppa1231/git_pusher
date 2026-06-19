# git-pusher

`git-pusher` - небольшой systemd-раннер для ежедневной активности в выбранных Git-репозиториях. Он выбирает случайное количество событий для каждого репозитория, выдерживает минимальный интервал между событиями, добавляет запись в служебный файл, делает `commit` и выполняет `push`.

## Возможности

- несколько репозиториев в одном конфиге;
- случайное количество коммитов от `0` до `max_daily_events`;
- окно активности по нужной таймзоне, например `Europe/Moscow`;
- минимальный интервал между коммитами через `min_interval_minutes`;
- итоговое уведомление владельцу в Telegram через HTTP notify API;
- работа без внешних Python-зависимостей;
- запуск каждый день через `systemd timer`.

## Конфиг

Скопируй `config.example.json` в `/etc/git-pusher/config.json` и укажи реальные репозитории:

```json
{
  "workdir": "/var/lib/git-pusher/repos",
  "timezone": "Europe/Moscow",
  "active_from": "09:00",
  "active_to": "23:00",
  "min_interval_minutes": 20,
  "max_daily_events": 10,
  "marker_file": ".activity-log.jsonl",
  "notify_url": "http://185.58.204.104:2005/notify",
  "notify_token_env": "NOTIFY_API_TOKEN",
  "notify_source": "git-pusher",
  "author_name": "Your Name",
  "author_email": "you@example.com",
  "repos": [
    {
      "name": "public",
      "url": "git@github.com:USER/PUBLIC_REPO.git",
      "branch": "main"
    },
    {
      "name": "private",
      "url": "git@github.com:USER/PRIVATE_REPO.git",
      "branch": "main"
    }
  ]
}
```

`min_interval_minutes` задает минимальную паузу между коммитами внутри одного репозитория. Если окно активности слишком короткое для выбранного количества событий, раннер уменьшит количество событий так, чтобы сохранить интервал.

## Уведомления

После каждого дневного запуска раннер отправляет итоговое уведомление:

- `info` в начале запуска с планом на день, количеством commit+push по репозиториям и ожидаемым временем финального отчета;
- `info`, если все запланированные commit+push выполнены;
- `critical`, если запуск остановился на ошибке.

В сообщениях указывается дата, план/факт commit+push, разбивка по репозиториям и время финального отчета. Секреты, токены и приватные ключи в payload не отправляются.

Токен берется только из env-переменной, по умолчанию `NOTIFY_API_TOKEN`. Для systemd положи его в `/etc/git-pusher/env`:

```bash
ssh moscow 'sudo install -m 600 -o git-pusher -g git-pusher /dev/null /etc/git-pusher/env'
ssh moscow 'sudo sh -c "printf \"%s\n\" \"NOTIFY_API_TOKEN=PASTE_TOKEN_HERE\" > /etc/git-pusher/env"'
```

После изменения env-файла перезапусти daemon:

```bash
ssh moscow 'sudo systemctl daemon-reload'
```

## Проверка локально

```bash
python3 git_pusher.py --config config.example.json --no-sleep
```

Без `--no-sleep` события будут распределены случайно в интервале `active_from` - `active_to`.

## Установка на сервер `moscow`

Подготовь `config.prod.json`, затем запусти:

```bash
bash scripts/install_moscow.sh moscow config.prod.json
```

Скрипт установит файлы в `/opt/git-pusher`, конфиг в `/etc/git-pusher/config.json` и включит `git-pusher.timer`.

Команды вручную:

```bash
ssh moscow 'sudo useradd --system --create-home --home-dir /var/lib/git-pusher --shell /usr/sbin/nologin git-pusher || true'
ssh moscow 'sudo mkdir -p /opt/git-pusher /etc/git-pusher /var/lib/git-pusher/repos'
ssh moscow 'sudo install -d -m 700 -o git-pusher -g git-pusher /var/lib/git-pusher/.ssh'
scp git_pusher.py moscow:/tmp/git_pusher.py
scp config.example.json moscow:/tmp/config.json
scp systemd/git-pusher.service systemd/git-pusher.timer moscow:/tmp/
ssh moscow 'sudo mv /tmp/git_pusher.py /opt/git-pusher/git_pusher.py'
ssh moscow 'sudo mv /tmp/config.json /etc/git-pusher/config.json'
ssh moscow 'sudo mv /tmp/git-pusher.service /etc/systemd/system/git-pusher.service'
ssh moscow 'sudo mv /tmp/git-pusher.timer /etc/systemd/system/git-pusher.timer'
ssh moscow 'sudo chown -R git-pusher:git-pusher /var/lib/git-pusher /opt/git-pusher'
ssh moscow 'sudo chown git-pusher:git-pusher /etc/git-pusher/config.json'
ssh moscow 'sudo chmod 600 /etc/git-pusher/config.json'
ssh moscow 'sudo systemctl daemon-reload'
ssh moscow 'sudo systemctl enable --now git-pusher.timer'
```

## SSH доступ

SSH ключ для пуша должен быть доступен пользователю `git-pusher`, например в `/var/lib/git-pusher/.ssh/id_ed25519`. Добавь public key в GitHub account или deploy keys с write-доступом. Затем добавь GitHub в `known_hosts`:

```bash
ssh moscow 'sudo -u git-pusher HOME=/var/lib/git-pusher ssh-keyscan github.com | sudo tee -a /var/lib/git-pusher/.ssh/known_hosts >/dev/null'
ssh moscow 'sudo chown git-pusher:git-pusher /var/lib/git-pusher/.ssh/known_hosts'
ssh moscow 'sudo chmod 600 /var/lib/git-pusher/.ssh/known_hosts'
```

Проверь доступ командой:

```bash
ssh moscow 'sudo -u git-pusher HOME=/var/lib/git-pusher ssh -T git@github.com'
```

## Эксплуатация

```bash
ssh moscow 'systemctl list-timers git-pusher.timer'
ssh moscow 'sudo systemctl start git-pusher.service'
ssh moscow 'journalctl -u git-pusher.service -n 100 --no-pager'
```

Если нужно запускать все выбранные события сразу без ожидания случайного времени:

```bash
ssh moscow 'sudo -u git-pusher HOME=/var/lib/git-pusher python3 /opt/git-pusher/git_pusher.py --config /etc/git-pusher/config.json --no-sleep'
```

## Тесты

```bash
python3 -m unittest discover -s tests
```
