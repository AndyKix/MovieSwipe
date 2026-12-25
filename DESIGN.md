---
name: MovieSwipe
description: Кинозал для выбора фильма в браузере и Telegram.
colors:
  background: "#13161b"
  panel: "#1c2027"
  raised: "#2c323b"
  text: "#f2f1ee"
  secondary: "#cbd0d8"
  muted: "#a4adbc"
  porcelain: "#eae6dc"
  ink: "#1b1d21"
  sage: "#acd1ad"
  tint: "#2b3b34"
  danger: "#ffabae"
typography:
  display:
    fontFamily: "Onest, sans-serif"
    fontWeight: 760
    letterSpacing: "-0.04em"
  body:
    fontFamily: "Onest, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.5
  caption:
    fontFamily: "Onest, sans-serif"
    fontSize: "14px"
    fontWeight: 400
rounded:
  control: "8px"
  frame: "12px"
spacing:
  sm: "8px"
  md: "16px"
  lg: "24px"
components:
  button-primary:
    backgroundColor: "{colors.porcelain}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
  button-yes:
    backgroundColor: "{colors.sage}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
---

# Кинозал

Зритель может начать подбор сразу или сначала посмотреть каталог. Обе кнопки видны над кадром. У кадра есть название фильма и ссылка на подробности.

## Цвет и форма

Фарфоровый цвет выделяет основное действие на графитовом фоне. Шалфейный отмечает выбранный раздел, положительную оценку и прогресс. У оценок всегда есть текст. У кнопок и постеров радиус углов 8 пикселей, у большого кадра — 12.

## Экраны

На экранах от 1080 пикселей меню располагается слева. На телефоне оно закреплено внизу, а содержимое можно прокрутить выше него. В Mini App фон и панель Telegram используют цвета сайта. Учитываем высоту окна и безопасные отступы устройства.

Шрифт Onest загружается с сервера приложения. Переменные цвета и размеров находятся в `cinema/static/cinema/style.css`, раскладка экранов — в `screens.css`, особенности Telegram — в `mini.css`.
