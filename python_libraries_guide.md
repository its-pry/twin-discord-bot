# Обучающий гайд по библиотекам Python

Библиотеки: `discord.py-self`, `asyncio`, `random`, `requests`, `json`, `os`

## 1. `os` — работа с операционной системой

Модуль `os` даёт доступ к функциям операционной системы: файлы, папки, переменные окружения.

```python
import os

# Текущая рабочая директория
print(os.getcwd())

# Список файлов в папке
print(os.listdir("."))

# Создать папку
os.makedirs("new_folder", exist_ok=True)

# Проверить существование файла/папки
print(os.path.exists("new_folder"))

# Соединить путь кроссплатформенно
path = os.path.join("data", "file.txt")
print(path)  # data/file.txt (или data\file.txt на Windows)

# Удалить файл
if os.path.exists("temp.txt"):
    os.remove("temp.txt")

# Переменные окружения (часто используются для хранения токенов!)
token = os.environ.get("DISCORD_TOKEN")
os.environ["MY_VAR"] = "value"

# Разделить путь на имя файла и расширение
name, ext = os.path.splitext("photo.png")
print(name, ext)  # photo .png

# Абсолютный путь
print(os.path.abspath("file.txt"))
```

### Основные функции os
| Функция | Описание |
|---|---|
| `os.getcwd()` | текущая директория |
| `os.listdir(path)` | список файлов в папке |
| `os.mkdir(path)` / `os.makedirs(path)` | создать папку (makedirs — с вложенными) |
| `os.remove(path)` | удалить файл |
| `os.rmdir(path)` | удалить пустую папку |
| `os.rename(old, new)` | переименовать |
| `os.path.exists(path)` | существует ли путь |
| `os.path.join(*parts)` | собрать путь |
| `os.path.isfile` / `os.path.isdir` | проверка типа |
| `os.environ` | словарь переменных окружения |

**Best practice:** храните секретные токены (например, токен Discord) в переменных окружения или `.env` файле, а не прямо в коде.

---

## 2. `json` — работа с JSON

JSON — формат обмена данными. Модуль `json` преобразует Python-объекты в JSON-строки и обратно.

```python
import json

data = {
    "name": "Alice",
    "age": 25,
    "is_admin": False,
    "roles": ["user", "moderator"]
}

# Python -> JSON строка
json_string = json.dumps(data, indent=4, ensure_ascii=False)
print(json_string)

# JSON строка -> Python объект
parsed = json.loads(json_string)
print(parsed["name"])

# Запись в файл
with open("data.json", "w", encoding="utf-8") as f:
    json.dump(data, f, indent=4, ensure_ascii=False)

# Чтение из файла
with open("data.json", "r", encoding="utf-8") as f:
    loaded = json.load(f)
    print(loaded)
```

### Основные функции json
| Функция | Описание |
|---|---|
| `json.dumps(obj)` | объект → JSON-строка |
| `json.loads(str)` | JSON-строка → объект |
| `json.dump(obj, file)` | объект → запись в файл |
| `json.load(file)` | чтение JSON из файла → объект |

Полезные параметры `dumps`/`dump`:
- `indent=4` — красивое форматирование с отступами
- `ensure_ascii=False` — сохраняет кириллицу как есть, а не в виде `\uXXXX`
- `sort_keys=True` — сортировать ключи

---

## 3. `random` — генерация случайных значений

```python
import random

# Случайное float число от 0 до 1
print(random.random())

# Случайное целое число в диапазоне (включительно)
print(random.randint(1, 10))

# Случайное число из range (по шагу)
print(random.randrange(0, 100, 5))

# Случайный элемент из списка
print(random.choice(["орёл", "решка"]))

# Несколько уникальных элементов
print(random.sample(range(1, 50), 6))  # например, лотерея

# Несколько элементов с повторениями
print(random.choices(["a", "b", "c"], k=5))

# Перемешать список (на месте)
cards = [1, 2, 3, 4, 5]
random.shuffle(cards)
print(cards)

# Случайное float в диапазоне
print(random.uniform(1.5, 5.5))

# Фиксировать "случайность" для повторяемости результатов
random.seed(42)
```

### Основные функции random
| Функция | Описание |
|---|---|
| `random.random()` | float от 0.0 до 1.0 |
| `random.randint(a, b)` | int от a до b включительно |
| `random.uniform(a, b)` | float от a до b |
| `random.choice(seq)` | один случайный элемент |
| `random.sample(seq, k)` | k уникальных случайных элементов |
| `random.choices(seq, k=n)` | k элементов, могут повторяться |
| `random.shuffle(list)` | перемешивает список на месте |
| `random.seed(n)` | задаёт начальное значение генератора |

---

## 4. `requests` — HTTP-запросы

Библиотека для отправки HTTP-запросов (GET, POST и т.д.) — например, обращение к веб-API.

```python
import requests

# GET-запрос
response = requests.get("https://api.github.com")
print(response.status_code)   # 200 = успех
print(response.json())        # тело ответа как Python dict/list
print(response.text)          # тело ответа как строка

# GET с параметрами (?key=value)
response = requests.get(
    "https://api.example.com/search",
    params={"q": "python", "limit": 10}
)

# POST-запрос с JSON телом
response = requests.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 25}
)

# Заголовки (например, авторизация)
headers = {
    "Authorization": "Bearer YOUR_TOKEN",
    "User-Agent": "MyApp/1.0"
}
response = requests.get("https://api.example.com/me", headers=headers)

# Обработка ошибок
try:
    response = requests.get("https://api.example.com", timeout=5)
    response.raise_for_status()  # выбросит исключение, если статус 4xx/5xx
except requests.exceptions.RequestException as e:
    print("Ошибка запроса:", e)

# Сессия (сохраняет куки/заголовки между запросами)
session = requests.Session()
session.headers.update({"Authorization": "Bearer TOKEN"})
r1 = session.get("https://api.example.com/a")
r2 = session.get("https://api.example.com/b")
```

### Основные функции requests
| Функция | Описание |
|---|---|
| `requests.get(url, params=, headers=)` | GET-запрос |
| `requests.post(url, json=, data=)` | POST-запрос |
| `requests.put/patch/delete(url)` | остальные HTTP-методы |
| `response.status_code` | код ответа (200, 404, 500...) |
| `response.json()` | распарсить тело ответа как JSON |
| `response.text` | тело ответа как строку |
| `response.raise_for_status()` | выбросить исключение при ошибке |
| `requests.Session()` | сессия с сохранением состояния |

---

## 5. `asyncio` — асинхронное программирование

`asyncio` позволяет выполнять несколько задач "одновременно" (конкурентно) в одном потоке — без блокировки программы во время ожидания (например, сетевых запросов). Именно на asyncio построен discord.py / discord.py-self.

```python
import asyncio

# Базовая асинхронная функция
async def say_hello():
    print("Привет...")
    await asyncio.sleep(2)  # неблокирующая пауза (не use time.sleep!)
    print("...мир!")

# Запуск асинхронной функции
asyncio.run(say_hello())

# Запуск нескольких задач одновременно
async def task(name, delay):
    await asyncio.sleep(delay)
    print(f"Задача {name} завершена")

async def main():
    # gather запускает корутины параллельно и ждёт всех
    await asyncio.gather(
        task("A", 2),
        task("B", 1),
        task("C", 3)
    )

asyncio.run(main())
# Задача B завершена (через 1 сек)
# Задача A завершена (через 2 сек)
# Задача C завершена (через 3 сек)

# Создание отдельной "фоновой" задачи
async def background():
    while True:
        print("работаю в фоне")
        await asyncio.sleep(5)

async def main2():
    task = asyncio.create_task(background())  # запускается сразу
    await asyncio.sleep(1)
    print("основная задача продолжает работу")
    task.cancel()  # остановить фоновую задачу

asyncio.run(main2())
```

### Основные функции/понятия asyncio
| Термин | Описание |
|---|---|
| `async def` | объявление асинхронной функции (корутины) |
| `await` | ожидание результата другой корутины без блокировки |
| `asyncio.run(coro())` | запускает event loop и выполняет корутину |
| `asyncio.sleep(sec)` | неблокирующая пауза |
| `asyncio.gather(*coros)` | параллельный запуск нескольких корутин |
| `asyncio.create_task(coro())` | запуск корутины как отдельной фоновой задачи |
| `task.cancel()` | отмена задачи |

**Важно:** внутри асинхронного кода нельзя использовать блокирующие функции (`time.sleep`, обычный `requests.get`) — они "замораживают" весь event loop. Для HTTP-запросов внутри async-кода используют `aiohttp` вместо `requests`.

---

## 6. `discord.py-self` — базовый пример клиента

Установка (не через обычный pip discord.py!):
```bash
pip install discord.py-self
```

### Простейший клиент

```python
import discord

client = discord.Client()

@client.event
async def on_ready():
    print(f"Вошли как {client.user}")

@client.event
async def on_message(message):
    # Игнорируем свои же сообщения, чтобы не зациклиться
    if message.author == client.user:
        return

    if message.content == "!привет":
        await message.channel.send(f"Привет, {message.author.name}!")

# token — токен пользовательского аккаунта (не токен бота!)
client.run("ТВОЙ_ТОКЕН")
```

### Основные события (`@client.event`)
| Событие | Когда срабатывает |
|---|---|
| `on_ready()` | клиент успешно подключился |
| `on_message(message)` | пришло новое сообщение |
| `on_message_edit(before, after)` | сообщение отредактировано |
| `on_message_delete(message)` | сообщение удалено |
| `on_member_join(member)` | новый участник зашёл на сервер |
| `on_reaction_add(reaction, user)` | добавлена реакция |

### Работа с сообщениями

```python
# Отправка текста
await message.channel.send("Текст сообщения")

# Отправка embed (красиво оформленное сообщение)
embed = discord.Embed(
    title="Заголовок",
    description="Описание",
    color=discord.Color.blue()
)
embed.add_field(name="Поле 1", value="Значение 1", inline=False)
embed.set_footer(text="Подвал сообщения")
await message.channel.send(embed=embed)

# Отправка файла/картинки
await message.channel.send(file=discord.File("картинка.png"))

# Реакция на сообщение
await message.add_reaction("👍")

# Получить канал по ID
channel = client.get_channel(123456789012345678)
await channel.send("Сообщение в конкретный канал")

# Получить пользователя по ID
user = await client.fetch_user(123456789012345678)
print(user.name)

# Удалить сообщение
await message.delete()

# Редактировать сообщение (если оно от вашего же аккаунта)
sent = await message.channel.send("Исходный текст")
await sent.edit(content="Отредактированный текст")
```

### Полезные атрибуты объекта `message`
| Атрибут | Описание |
|---|---|
| `message.content` | текст сообщения |
| `message.author` | автор (объект User/Member) |
| `message.channel` | канал, где отправлено |
| `message.guild` | сервер (None, если ЛС) |
| `message.attachments` | прикреплённые файлы |
| `message.mentions` | список упомянутых пользователей |

### Использование `commands.Bot` (более удобная структура команд)

```python
from discord.ext import commands

bot = commands.Bot(command_prefix="!", self_bot=True)

@bot.event
async def on_ready():
    print(f"Готово: {bot.user}")

@bot.command()
async def ping(ctx):
    await ctx.send("Pong!")

@bot.command()
async def echo(ctx, *, text: str):
    await ctx.send(text)

bot.run("ТВОЙ_ТОКЕН")
```

---

## 7. Как эти библиотеки сочетаются друг с другом

Типичный сценарий: discord-клиент (асинхронный, основан на `asyncio`) получает сообщение → делает HTTP-запрос через `requests` к внешнему API → парсит ответ через `json` → сохраняет результат в файл, путь к которому строится через `os.path` → выбирает случайный элемент ответа через `random`.

```python
import discord
import requests
import json
import os
import random

client = discord.Client()

@client.event
async def on_message(message):
    if message.author == client.user:
        return

    if message.content == "!факт":
        # Внимание: requests — блокирующий вызов;
        # в реальном проекте для async лучше использовать aiohttp
        response = requests.get("https://api.example.com/facts")
        data = response.json()

        fact = random.choice(data["facts"])

        # Сохраняем историю в JSON-файл
        log_path = os.path.join("logs", "facts_log.json")
        os.makedirs("logs", exist_ok=True)

        history = []
        if os.path.exists(log_path):
            with open(log_path, "r", encoding="utf-8") as f:
                history = json.load(f)

        history.append(fact)
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=4, ensure_ascii=False)

        await message.channel.send(fact)

client.run("ТВОЙ_ТОКЕН")
```

---

## Итоговая шпаргалка

| Библиотека | Для чего | Ключевые вызовы |
|---|---|---|
| `os` | файлы, папки, переменные окружения | `os.path.join`, `os.environ`, `os.listdir` |
| `json` | сериализация данных | `json.dumps`, `json.loads`, `json.dump`, `json.load` |
| `random` | случайные значения | `random.choice`, `random.randint`, `random.shuffle` |
| `requests` | HTTP-запросы | `requests.get`, `requests.post`, `.json()` |
| `asyncio` | асинхронность | `async/await`, `asyncio.run`, `asyncio.gather` |
| `discord.py-self` | автоматизация аккаунта Discord | `@client.event`, `on_message`, `channel.send` |

Помни про предупреждение из начала документа насчёт `discord.py-self` — используй эти знания ответственно и в рамках правил платформ, с которыми работаешь.
