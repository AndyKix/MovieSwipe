# Развёртывание под /movieswipe/

Пример рассчитан на Ubuntu, Python 3.12 и Nginx, который завершает HTTPS на том же хосте. Перед установкой проверьте свободный порт, активный сайт, сертификат и его продление. Сохраните текущую конфигурацию Nginx. На машине с действующим ботом используйте отдельного системного пользователя movieswipe без интерактивного входа.

1. Поместите чистую копию репозитория в `/srv/movieswipe/app`. Создайте виртуальное окружение `python3.12 -m venv /srv/movieswipe/venv` и установите зависимости через `/srv/movieswipe/venv/bin/python -m pip install -r requirements.txt` из каталога приложения.
2. Создайте каталог данных `/var/lib/movieswipe`, владелец movieswipe, права 0700. Выдайте пользователю приложения доступ на чтение к исходникам и запуску Gunicorn. Каталог staticfiles должен быть доступен для записи при сборке и для чтения Nginx.
3. Подготовьте `/etc/movieswipe.env`, доступный только root и группе movieswipe. Укажите отдельный случайный SECRET_KEY, DEBUG=False, ALLOWED_HOSTS с реальным именем или IP без схемы и порта, APP_PREFIX=/movieswipe, DATABASE_PATH=/var/lib/movieswipe/db.sqlite3 и TMDB_TOKEN для реального каталога. Не используйте локальный ключ разработки.
4. Из каталога проекта выполните под пользователем movieswipe с загруженным окружением следующие команды. В production при обновлении сначала сделайте резервную копию базы.

```bash
set -a
. /etc/movieswipe.env
set +a
. /srv/movieswipe/venv/bin/activate
python manage.py check --deploy
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py sync_titles --pages 2
python manage.py createsuperuser
```

Без токена для демонстрации доступна команда `python manage.py sync_titles --demo`. Не вводите секреты в публичных файлах. В production Django ожидает HTTPS от доверенного прокси. Опции HSTS для всех поддоменов и включения в preload по умолчанию выключены. Предупреждения W005 и W021 ожидаемы. Не включайте их для общего хоста без согласования с владельцами остальных сервисов.

5. Проверьте пути в [movieswipe.service](movieswipe.service), установите unit в /etc/systemd/system и выполните `sudo systemctl daemon-reload`, затем `sudo systemctl enable --now movieswipe`. Проверьте `systemctl status movieswipe` и логи.
6. Добавьте [правила маршрутизации](nginx-location.conf) внутрь существующего блока HTTPS. Завершающий слеш в proxy_pass срезает префикс перед передачей запроса Django. При обычном Nginx проверьте `sudo nginx -t` до перезагрузки конфигурации.

**Если Nginx в Docker.** 127.0.0.1 внутри контейнера обычно указывает на сам контейнер. Шаблон выше нельзя применять без адаптации. Один из вариантов — примонтировать выделенный каталог сокета Gunicorn в Nginx, заменить bind на unix-сокет, дать группе Nginx доступ к сокету и использовать именованный upstream с этим сокетом. Примонтируйте staticfiles только для чтения, проверьте конфигурацию внутри контейнера. Не публикуйте порт Gunicorn в интернете.

Проверьте главную, админку, префикс статики, копирование ссылки и завершение голосования с другого устройства. Проверьте основной сайт и бота после изменений. При ошибке верните исходный блок Nginx и остановите только movieswipe. При обновлении запускайте проверки, миграции, сборку статики и перезапуск приложения. Предусмотрите регулярную очистку устаревших сессий через `python manage.py clearsessions`.

## Домен MovieSwipe

На действующем VPS оба имени `movieswipe.fun` и `www.movieswipe.fun` указывают на один IPv4. Отдельный виртуальный хост Nginx перенаправляет HTTP и www на HTTPS без www. Корень открывает `/movieswipe/`. В Django значение `APP_PREFIX=/movieswipe` сохраняется, в `ALLOWED_HOSTS` перечислены основной домен и прежний IP. Прокси передаёт в Django имя соответствующего хоста, чтобы ссылки в приглашениях и QR-кодах совпадали с адресом комнаты.

Сертификат для двух имён выпускается через Certbot с подтверждением по HTTP. Путь `/.well-known/acme-challenge/` на обоих именах обслуживается из общего каталога проверки. Таймер `movieswipe-cert.timer` ежедневно запускает проверку продления. Состояние можно проверить командами `systemctl list-timers movieswipe-cert.timer` и `journalctl -u movieswipe-cert.service`. После обновления проверьте HTTPS, статику, вход в админку и маршрут `/movieswipe/telegram/` на новом домене.

## Telegram Mini App

В [BotFather](https://t.me/BotFather) включите [Main Mini App](https://core.telegram.org/bots/webapps#launching-the-main-mini-app). Укажите внешний HTTPS-адрес маршрута Django `telegram` с завершающим слешем. Для сайта под префиксом путь будет `/movieswipe/telegram/`. Кнопку чата можно настроить через [setChatMenuButton](https://core.telegram.org/bots/api#setchatmenubutton), указав прямой HTTPS-адрес маршрута запуска. Ссылку `https://t.me/USERNAME?startapp` можно использовать отдельно для запуска из чата.

Храните имя без @ в `TELEGRAM_BOT_NAME` и токен в `TELEGRAM_BOT_TOKEN`. На VPS эти переменные вынесены в отдельный файл `/etc/movieswipe-telegram.env` с владельцем root и правами 0600. Только веб-служба получает этот файл через параметр `EnvironmentFile=-/etc/movieswipe-telegram.env` в разделе `[Service]` дополнения systemd. После изменения конфигурации выполните `sudo systemctl daemon-reload` и `sudo systemctl restart movieswipe.service`. При отсутствии переменных веб-сайт доступен, маршрут запуска возвращает 404.

После установки зависимостей и миграций соберите статику, включая `cinema/telegram.js`. Если контейнер Nginx использует отдельный каталог, синхронизируйте с ним файлы и проверьте содержимое JS и CSS по HTTPS. Прокси должен передавать политику Content-Security-Policy из Django без второго заголовка, запрещающего загрузку Telegram. Отдельная политика для Mini App разрешает скрипт Telegram и встраивание в Telegram Web. Обычная версия и админка сохраняют запрет на встраивание. Проверяйте запуск и ссылку на комнату внутри Telegram. В обычном браузере на странице запуска есть переход к веб-версии.

Если внешний скрипт Telegram не загрузился, страница запуска пробует передать подписанные данные из фрагмента URL через обычную форму. Проверки подписи, возраста и CSRF сохраняются. Для диагностики проверьте вход из меню и из приглашения на Android и на ПК. Не записывайте initData в журналы.

## Ежедневное обновление каталога

Сначала выполните миграции, в том числе `cinema.0005_catalog_progress`. Для импорта нужны рабочий TMDB_TOKEN в /etc/movieswipe.env, миграции и те же пути к базе и приложению, что у веб-службы. Команды запускаются из корня репозитория на сервере.

```bash
sudo systemd-analyze verify "$PWD/deploy/movieswipe-sync.service" "$PWD/deploy/movieswipe-sync.timer"
sudo install -m 0644 deploy/movieswipe-sync.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now movieswipe-sync.timer
sudo systemctl start movieswipe-sync.service
sudo systemctl list-timers --all movieswipe-sync.timer
sudo journalctl -u movieswipe-sync.service -n 20 --no-pager
```

Таймер запускает импорт в 02:15 UTC каждый день. После простоя пропущенный запуск выполняется при включении таймера. Сервис работает от пользователя movieswipe с низким приоритетом и ограничением памяти 180 МиБ. Он запускает команду один раз и после успешной работы переходит в состояние inactive. Постоянно активен только таймер. Для внепланового обновления запустите службу командой `sudo systemctl start movieswipe-sync.service`.

Служба вызывает `sync_titles --scheduled`. При первом запуске она проверяет страницы 1–10 и 11–15 для каждого формата. Далее меняется только дополнительный диапазон. Если до конца списка осталось меньше пяти страниц, служба обработает остаток и в следующий раз начнёт со страницы 11. Записи вне текущей выборки попадают на повторную проверку через семь календарных дней после обновления.

При повторном старте в те же сутки UTC служба пропускает уже завершённые форматы и проверяет кэш картинок. Ручная команда с `--pages` работает отдельно, проверяет также все опубликованные карточки и не двигает указатели. В журнале видны диапазоны страниц, следующие позиции, число проверенных старых карточек и количества добавленных, обновлённых и пропущенных карточек. Сбой отдельного запроса останавливает импорт с ошибкой. Завершённые записи остаются в базе. Повторная попытка выполняется через 15 минут, лимит составляет три запуска за шесть часов. Для остановки расписания используйте `sudo systemctl disable --now movieswipe-sync.timer`. Если уже запущен импорт или ожидается повторная попытка, отдельно остановите службу через `sudo systemctl stop movieswipe-sync.service`.

## Постеры и фоны

Django отдаёт файлы по пути `/movieswipe/images/` через существующий маршрут прокси. Пользователь movieswipe должен иметь право создавать подкаталог `tmdb-images` рядом с базой SQLite. Публиковать весь каталог базы через Nginx нельзя.

После первого развёртывания выполните `python manage.py cache_images` в окружении службы от имени movieswipe. Повторный запуск пропускает скачанные файлы. Проверьте счётчики для размеров w500 и w1280 и откройте постер из каталога. После успешного импорта из TMDB команда sync_titles запускает загрузку автоматически. Для демо команду запускают отдельно. Серверу нужен исходящий HTTPS к image.tmdb.org.

Файлы, которые больше не нужны каталогу и записаны более семи дней назад, удаляются при очередной подготовке кэша. Если загрузка прервалась, проверьте доступ к TMDB и повторите команду. Для отдельного отсутствующего изображения возможна повторная загрузка при первом запросе.

## Ручное обновление

После миграции 0007 установите также новую версию плановой службы. Обе службы используют `/usr/bin/flock` и один файл блокировки. Веб-процесс и службы работают под movieswipe, база расположена в `/var/lib/movieswipe`. Из каталога проекта выполните

```bash
sudo install -d -o movieswipe -g movieswipe -m 0700 /var/lib/movieswipe/catalog-refresh
sudo install -m 0644 deploy/movieswipe-sync.service deploy/movieswipe-refresh.{path,service} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now movieswipe-refresh.path movieswipe-sync.timer
sudo systemctl status movieswipe-refresh.path
```

Django создаёт один файл pending в каталоге catalog-refresh рядом с базой. Наблюдатель systemd запускает run_refresh, который вызывает sync_titles --pages 10, записывает результат и освобождает очередь. При сбое проверьте `sudo journalctl -u movieswipe-refresh.service -n 30`. При штатной работе после завершения служба неактивна, а наблюдатель ожидает следующего запроса. Для другой папки базы измените пути к маркеру и общей блокировке во всех трёх файлах.
