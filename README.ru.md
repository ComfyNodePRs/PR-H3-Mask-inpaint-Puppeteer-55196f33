# ComfyUI H3 Mask inpaint Puppeteer

[English](README.md) · **Русский** · [简体中文](README.zh-CN.md)

**Редактор видеомасок для MiniMax H3 в ComfyUI.** Записывает движение масок и автоматически готовит ролик к H3 на 24 FPS с подходящими размерами и числом кадров.

- **MiniMax H3 Fun ControlNet** — `mask_video` объединяет все фигуры в одну маску для перегенерации.
- **MiniMax H3 Reference to Video** — `reference_video` выдаёт ролик с цветными метками, которые движутся независимо. Назовите цвета в промпте, например «Замени красный квадрат машиной».
- **В комплекте два узла** — **H3 Mask inpaint Puppeteer** готовит ролик и маски, а **H3 Part Splitter** режет этот ролик на допустимые для H3 части, чтобы сцена могла быть длиннее одной генерации.

![Редактор H3 Mask inpaint Puppeteer с тремя цветными масками поверх видео](media/h3-mask-puppeteer.jpg)

[Посмотреть пример видео с выхода узла (MP4)](media/h3-example.mp4)

![Двухэтапный пример inpaint, собранный на двух узлах (постер MP4)](media/h3-inpaint-splitter-example.jpg)

[Посмотреть пример inpaint в два этапа с разрезанием (MP4)](media/h3-inpaint-splitter-example.mp4) · [Пример workflow (JSON)](examples/Example-H3-Mask-inpaint-Puppeteer-H3-Part-Splitter.json)

## Установка с GitHub

Выполните команду в папке `ComfyUI/custom_nodes`, затем перезапустите ComfyUI:

```bash
git clone https://github.com/Konstantin-Raw-Fantasy/H3-Mask-inpaint-Puppeteer.git
```

Установка через **ComfyUI Manager** появится после регистрации узла в Comfy Registry. Пока используйте GitHub.

## Быстрый старт

1. Добавьте **H3 Mask inpaint Puppeteer**, загрузите ролик, нажмите **Run**, затем **Launch Mask Editor**.
2. Нажмите **Add mask**, выберите цвет и кликните по видео, чтобы поставить маску.
3. **Play** — один раз кликните ЛКМ по маске и двигайте мышь без удержания кнопки. Повторный клик отпустит маску. **Start Manual** — выберите кадр и перетащите маску с зажатой ЛКМ.
4. Проверьте движение через **Preview**, нажмите **Save mask & return**, затем снова **Run**.

**Колёсико мыши** — прокрутите вниз, чтобы уменьшить маску и обозначить удаление от зрителя, или вверх, чтобы увеличить её и обозначить приближение.

## Сцены длиннее одной генерации: H3 Part Splitter

Добавьте **H3 Part Splitter** и подключите в него фиолетовый выход **split** узла Puppeteer. В **Duration (s)** укажите длину этой части, значение **0** берёт остаток. Чтобы продолжить сцену, подключите выход **split** этого узла в следующий сплиттер.

В **context_length** поставьте число кадров, которое ваш extend-узел закрепляет в начале этой части, и такое же число укажите в самом extend-узле; для первой части сцены используйте **0**. Сплиттер отдаёт это число и своим выходом, поэтому его можно подключить, а не вводить. Фактическая длина части видна на ноде после прогона.

## Примеры подключения

**Fun ControlNet** — подключите `mask_video` к `mask`, а `source_video` к `source_video`. Все фигуры объединяются в одну маску для перерисовки.

![Подключение H3 Mask inpaint Puppeteer к Apply MiniMax H3 Fun ControlNet](media/h3-controlnet-connection.png)

**Reference to Video** — подключите `reference_video` к `ref_video_0` и передайте ширину, высоту и число кадров с выходов Puppeteer. В промпте указывайте цвета меток в `<Video 1>`.

![Подключение H3 Mask inpaint Puppeteer к MiniMax H3 Reference to Video](media/h3-reference-connection.png)

## Требования

Нужна сборка ComfyUI с нативными узлами MiniMax H3 и загрузкой видео. Для редактора не нужны ни дополнительные Python-пакеты, ни VHS. Для генерации или редактирования видео понадобятся соответствующие файлы моделей MiniMax H3.

## Лицензия

[MIT](LICENSE). Форк [BISAM20/ComfyUI-AnimatedMaskEditor](https://github.com/BISAM20/ComfyUI-AnimatedMaskEditor) с сохранением авторства оригинала.
