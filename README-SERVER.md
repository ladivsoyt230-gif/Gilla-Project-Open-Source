# Gilla — свой сервер + сборка Quest APK через GitHub Actions

Репозиторий: `ladivsoyt230-gif/Gilla-Project-Open-Source` (форк `Tdiz-1/Gilla-Project-Open-Source`), ветка **V82**, Unity **6000.3.21f1**, Android/Quest.

> **Как устроена игра (важно понимать).**
> В исходниках Gilla нет собственного серверного бинарника. Мультиплеер идёт через облако **Photon Fusion + Photon Voice**, а аккаунты, магазин и админка — через **PlayFab** (CloudScript + Economy). Поэтому «свой сервер» = **свои приложения Photon и свой PlayFab title**, на которые переключается игра. Никакой отдельный процесс на машине поднимать не нужно: после создания приложений и деплоя CloudScript/каталога сервер работает в облаке Photon/PlayFab, а игра ходит на него по ID из настроек.

## Что положить в форк

Скопируй содержимое папки `gilla-server-kit/` в корень репозитория (ветка `V82`):

```
.github/workflows/build-quest-apk.yml   # сборка APK в GitHub Actions
scripts/configure_servers.py            # подстановка серверных ID в ассеты Unity
scripts/setup_playfab.py                # деплой CloudScript + Economy v2 каталога в твой PlayFab
scripts/check_servers.py                # проверка конфигурации и живого PlayFab
README-SERVER.md                        # эта инструкция
```

Проще всего:

```bash
git clone --depth 1 --branch V82 https://github.com/ladivsoyt230-gif/Gilla-Project-Open-Source.git gilla
cd gilla
cp -r /путь/к/gilla-server-kit/. .
git add .github scripts README-SERVER.md
git commit -m "Add own-server setup and APK build workflow"
git push origin V82
```

## Шаг 1. Photon (Fusion + Voice)

1. Зарегистрируйся на <https://dashboard.photonengine.com>.
2. **Create New App** → Type: **Fusion** → скопируй **App ID** (GUID вида `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`).
3. **Create New App** → Type: **Voice** → скопируй **App ID**.
   - Нужны именно разные приложения: Fusion и Voice (Fusion AppId не работает для голоса).
   - Бесплатный тариф даёт **20 CCU на каждое приложение**. Сейчас игра работает как раньше, с одним AppId; если понадобится больше 20 онлайн — в конец есть пошаговая инструкция, как добавить ещё AppId без правок кода.
4. Запомни регион (ближайший: `eu`, `usw` и т.д.).

## Шаг 2. PlayFab

1. Зарегистрируйся на <https://playfab.com> → в **Game Manager** создай **New title**.
2. Скопируй **Title ID** (вверху Game Manager).
3. **Title settings → Secret Keys → New secret key** → скопируй ключ (показывается один раз).
4. В **Title settings → API Features** сними галочку **Disable player creation using Client/LoginWithCustomId** (иначе игра не сможет войти).
5. Разверни серверную часть (CloudScript, каталог, валюты, твой будущий owner-статус):

```bash
python3 scripts/setup_playfab.py \
  --title-id <TITLE_ID> \
  --secret-key <SECRET_KEY>
```

Скрипт повторяет то, что делает меню Unity `Gilla → PlayFab → Upload Economy v2 Catalog`, но работает без Unity:
включает Economy v2 (content type `gameitem`), создаёт валюты `CO` (Coins) и `BO` (Bolts), загружает 156 предметов + 11 маркеров бандлов + 11 бандлов = **180 позиций каталога**, а также загружает и публикует `gilla_cloudscript.js` через `Admin/UpdateCloudScript`.
Секретный ключ никуда не пишется и не печатается. Скрипт идемпотентен — повторный запуск обновляет существующие позиции.

6. **Owner-статус в игре.** После первого входа в игру с твоим Title ID открой Game Manager → **Players**, найди свой PlayFab ID и выполни:

```bash
python3 scripts/setup_playfab.py --title-id <TITLE_ID> --secret-key <SECRET_KEY> \
  --owner-playfab-id <ТВОЙ_PLAYFAB_ID>
```

(или запусти workflow **Actions → Deploy PlayFab Server** и укажи PlayFab ID в поле `owner_playfab_id` — он возьмёт Title ID и Secret Key из секретов репозитория).

Скрипт пропишет тебя в Title Internal Data `GillaStaff` (`{"owner":["..."]}`) — это то же самое, что `STAFF` в CloudScript. После этого в игре откроется owner-меню (в шлеме — удерживать **Y** на левом контроллере, в редакторе — **M**).
   - Публичные теги `CreatorTag` / `BetaTag` / `VipTag` выдаются в Game Manager → Players → Inventory (V2) по Friendly ID.

## Шаг 3. Секреты GitHub Actions

В форке: **Settings → Secrets and variables → Actions → New repository secret**.

| Секрет | Что это |
|---|---|
| `PHOTON_FUSION_APP_ID` | App ID основного приложения Fusion (рабочий вариант по умолчанию) |
| `PHOTON_FUSION_APP_IDS` | Необязательно: список Fusion App ID через запятую/пробел/переносы — когда захочешь масштабировать CCU (приоритетнее одиночного) |
| `PHOTON_VOICE_APP_ID` | App ID приложения Voice (рабочий вариант по умолчанию) |
| `PHOTON_VOICE_APP_IDS` | Необязательно: список Voice App ID в том же порядке, что и Fusion (для голоса при нескольких шардах) |
| `PLAYFAB_TITLE_ID` | Title ID твоего PlayFab-тайтла |
| `UNITY_EMAIL` | Email Unity-аккаунта |
| `UNITY_PASSWORD` | Пароль Unity-аккаунта |
| `UNITY_LICENSE` | base64 файла лицензии Unity Personal (`.ulf`) |

### Как получить `UNITY_LICENSE` (Personal, бесплатно)

Unity не даёт собирать в CI без активной лицензии. Порядок (см. <https://game.ci/docs/github/activation>):

1. Установи **Unity Hub** (Windows/macOS/Linux x64) и войди в Unity-аккаунт.
2. В Unity Hub: **Preferences → Licenses → Add → Get a free personal license** (редактор ставить не обязательно).
3. Забери файл лицензии:
   - Windows: `C:\ProgramData\Unity\Unity_lic.ulf`
   - macOS: `/Library/Application Support/Unity/Unity_lic.ulf`
   - Linux: `~/.local/share/unity3d/Unity/Unity_lic.ulf`
   (если файла нет — в Hub нажми **Add → Get a free personal license** ещё раз; в новых версиях Hub он кладёт `.ulf` в `C:\ProgramData\Unity\` или `%LOCALAPPDATA%\Unity\`.)
4. Закодируй в base64 без переносов строк и положи результат в секрет `UNITY_LICENSE`:

```bash
base64 -w0 Unity_lic.ulf
```

5. После получения `.ulf` выйди из Unity-аккаунта в Hub (**Sign out**), чтобы лицензия не «держалась» за твоим компьютером (у Personal ограниченное число мест).

> Ручная активация через `.alf` на <https://license.unity3d.com/manual> для Personal больше не работает («Unity no longer supports manual activation of Personal licenses»). Для CI-раннеров на Linux/ARM (как этот) `unity license activate --personal` тоже невозможен: Unity не выпускает licensing client для ARM. Поэтому `.ulf` нужен именно из Unity Hub.

## Шаг 4. Сборка APK

1. **Actions → Build Gilla Quest APK → Run workflow**, выбери регион Photon (по умолчанию `usw`) и запусти.
2. Workflow:
   - патчит `PhotonAppSettings.asset` и `PlayFabSharedSettings.asset` твоими ID из секретов (в репозиторий секреты не коммитятся);
   - собирает Android-проект кастомным образом `unityci/editor:ubuntu-6000.3.21f1-android-4.0.0` через `game-ci/unity-builder@v4`;
   - выкладывает `Gilla-Quest.apk` в артефакт **Gilla-Quest-APK**.
3. Скачай артефакт и установи на Quest:
   - `adb install Gilla-Quest.apk` или через SideQuest.

Первый запуск занимает долго (импорт 7-гигабайтного проекта: ориентируйся на 40–90+ минут); последующие — быстрее за счёт кэша `Library`. Раннер освобождает диск шагом `free-disk-space`, иначе 14 ГБ не хватает.

Также можно собрать релиз по тегу:

```bash
git tag v82-server-1 && git push origin v82-server-1
```

Workflow соберёт APK и прикрепит его к GitHub Release.

## Шаг 5. Проверка

```bash
PLAYFAB_TITLE_ID=<TITLE_ID> PLAYFAB_SECRET_KEY=<SECRET_KEY> \
  python3 scripts/check_servers.py --project-dir . --expect-items 180
```

Проверяет: корректность GUID Photon и Title ID в ассетах, вход в PlayFab с ключом, наличие задеплоенного CloudScript, включённую Economy v2 с `gameitem`, валюты `CO`/`BO` и количество позиций каталога.

## Если что-то не работает

| Симптом | Причина / решение |
|---|---|
| Игра не подключается к комнатам | В `AppIdFusion` не ID Fusion-приложения или пустой `FixedRegion`. Перезапусти `configure_servers.py` и пересобери APK. |
| Нет голосового чата | `AppIdVoice` — не ID приложения типа Voice. |
| PlayFab «Title not found» / не логинит | Неверный `PLAYFAB_TITLE_ID` или не снята галочка **Disable player creation using Client/LoginWithCustomId**. |
| Магазин пуст / ошибка экономики | Не запускался `setup_playfab.py` (или упал — запусти и смотри вывод; проверь Game Manager → Economy → Catalog (V2), там должно быть 180 позиций). |
| Нет owner-меню | Не выполнен шаг с `--owner-playfab-id` (или ID не совпадает с твоим PlayFab ID). |
| Сборка падает на активации Unity | Истёк/неверный `UNITY_LICENSE` (Personal-лицензия требует периодической ре-активации) или неверные `UNITY_EMAIL`/`UNITY_PASSWORD`. |
| Сборка падает по месту на диске | Проверь, что шаг `free-disk-space` на месте и не пропущен. |

## Ограничения

- Аккаунты Photon, PlayFab и Unity нельзя создать автоматически за тебя — нужна регистрация и вход. Всё остальное (конфиги, деплой CloudScript и каталога, workflow, проверку) делают скрипты.
- Файлы кита уже загружены в форк (`V82`). Секреты GitHub Actions (`UNITY_LICENSE`, `UNITY_PASSWORD`, `PHOTON_*`, `PLAYFAB_TITLE_ID`) и запуск workflow делает ассистент после того, как ты пришлёшь значения через защищённую карточку.
- Сборка проверяется только на реальных секретах: без `UNITY_LICENSE` и ID серверов workflow не пройдёт.

## CCU: сейчас как раньше, готово к масштабированию

**Сейчас ничего менять не нужно.** Игра работает как раньше на одном Fusion AppId (`PHOTON_FUSION_APP_ID`, 20 CCU) и одном Voice AppId. Всё готово к улучшению: механизм нескольких шардов уже вшит в код и включается сам, как только в секрете появится список App ID.

- **Один AppId** — поведение 1-в-1 как раньше (до 20 CCU).
- **Несколько AppId** — игроки сами распределяются по шардам; для 100 CCU хватит 5 Fusion AppId (5×20), а 10 AppId дадут запас 200 CCU. Сколько укажешь — столько шардов и будет, правки кода не нужны.

### Как устроено (когда AppId несколько)

- **Публичный вход без кода**: игрок выбирает шард по своему постоянному id и заходит в публичную комнату через matchmaking Fusion; при переполнении шарда (20 CCU) автоматически пробует следующий.
- **Публичная комната для пати**: лидер опрашивает список комнат на всех AppId и выбирает самую свободную/создаёт новую на шарде с наименьшей нагрузкой.
- **Код комнаты (друзья, пати)**: шард определяется хешем кода комнаты, поэтому все, кто вводит один код, попадают на один и тот же AppId.
- **Счётчик онлайна**: игра суммирует игроков по всем доступным AppId.

### Как добавить ещё сервер (CCU) потом — сам, без меня

1. **Photon Dashboard** → **Create New App** → Name, например `Grilla-2` → Type **Fusion** → Create → скопируй **App ID** (GUID вида `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`).
2. **GitHub** → **Settings → Secrets and variables → Actions** → секрет **`PHOTON_FUSION_APP_IDS`** → вставь ID через запятую (можно по одному на строку или через пробел — скрипт сам разберёт). Старый `PHOTON_FUSION_APP_ID` можно оставить.
   - Пример на 5 AppId: `id1,id2,id3,id4,id5` (это 100 CCU). Можно добавить ещё, хоть 10 — код поддерживает любое количество.
3. **Голос (по желанию):** Photon Voice считается отдельно (свои 20 CCU на приложение). Для голоса на несколько шардов создай приложения типа **Voice** (не Fusion!) и добавь их ID в `PHOTON_VOICE_APP_IDS` в том же порядке, что и Fusion. Если Voice один — останется `PHOTON_VOICE_APP_ID`, он будет использован на всех шардах.
4. **Actions → Build Gilla Quest APK → Run workflow** → дождись окончания → скачай `Gilla-Quest.apk` → установи на Quest. При сборке `scripts/configure_servers.py` пропишет первый Fusion AppId в `PhotonAppSettings.asset`, а все пары `fusion,voice` — в `Assets/Resources/fusion_shards.txt` внутри APK.

> Список серверов зашивается в APK при сборке, поэтому после изменения секрета нужна новая сборка и переустановка. Старые APK продолжат работать со старым списком. Лимит бесплатного тарифа: 20 CCU на каждый AppId (5 AppId = 100 CCU, 10 AppId = 200 CCU).
