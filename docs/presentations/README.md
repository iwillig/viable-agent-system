# Presentations

Write a Markdown file in this directory with YAML title metadata and level-one (`#`) slide headings. Build it from the repository root:

```sh
just presentation introduction
just serve
```

Open <http://localhost:4000/presentations/introduction.html>. The argument is the filename without `.md` and may contain letters, numbers, underscores, and hyphens. Generated files are placed in `docs/build/presentations/` and removed by `just clean`.

To reuse a diagram, include its PlantUML source in a fenced block. Paths are relative to this directory:

````markdown
```{.plantuml caption="System context"}
!include ../diagrams/system-context.plantuml
```
````

Slidy, Pure CSS, and Cascadia Code load from external websites, so viewing the presentation requires network access. The diagram's SVG names Cascadia Code; viewers need the font installed locally for the SVG to use it.
