FROM python:3.13.13-alpine3.23

RUN apk add --no-cache tzdata git ca-certificates

# Настройка часового пояса
ENV TZ=Europe/Moscow
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

WORKDIR /app

# Копируем зависимости и устанавливаем их
COPY . .
RUN pip install --upgrade --no-cache-dir poetry poetry-dotenv-plugin
RUN poetry install

CMD ["crond", "-f"]
