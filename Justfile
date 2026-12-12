# Recipes run from the project root.
alias html := build-html
alias pdf := build-pdf
alias manual := build-manual
alias c := clean

sections := `yq -r '.sections | map("../" + .) | join(" ")' docs/metadata.yml`

[private]
prepare-docs:
    mkdir -p docs/build

# Install Python dependencies (requires pipenv).
install:
    pipenv install

# Build the documentation as HTML.
[working-directory('docs/build')]
build-html: prepare-docs
    PANDOC_INCLUDE_NOT_FOUND_ERROR=1 pipenv run pandoc --metadata-file ../metadata.yml --metadata include-entry=.. --resource-path=.. \
      --template ../templates/template.html \
      --toc --toc-depth=2 --highlight-style=tango \
      -F pandoc-include -F pandoc-plantuml -f markdown -t html {{sections}} -o index.html

# Build the PDF (requires XeLaTeX and the Cascadia Code font installed).
[working-directory('docs/build')]
build-pdf: prepare-docs
    PANDOC_INCLUDE_NOT_FOUND_ERROR=1 pipenv run pandoc --metadata-file ../metadata.yml --metadata include-entry=.. --resource-path=.:.. \
      --toc --toc-depth=5 --pdf-engine=xelatex \
      -V 'mainfont=Cascadia Code' -V 'sansfont=Cascadia Code' -V 'monofont=Cascadia Code' \
      -F pandoc-include -F pandoc-plantuml -f markdown -t pdf {{sections}} -o index.pdf

# Build one docs/NAME.md file as docs/build/pdf/NAME.pdf.
[working-directory('docs/build'), positional-arguments]
pdf-section name: prepare-docs
    case "$1" in ''|*[!a-zA-Z0-9_-]*) echo 'Use a document name containing only letters, numbers, _ or - (without .md).' >&2; exit 2;; esac
    test -f "../$1.md" || { echo "Document not found: docs/$1.md" >&2; exit 1; }
    mkdir -p pdf
    PANDOC_INCLUDE_NOT_FOUND_ERROR=1 pipenv run pandoc --metadata include-entry=.. --resource-path=.:.. \
      --pdf-engine=xelatex \
      -V 'mainfont=Cascadia Code' -V 'sansfont=Cascadia Code' -V 'monofont=Cascadia Code' \
      -F pandoc-include -F pandoc-plantuml -f markdown -t pdf "../$1.md" -o "pdf/$1.pdf"

# Combine the sections into a Markdown context file.
[working-directory('docs/build')]
build-context: prepare-docs
    PANDOC_INCLUDE_NOT_FOUND_ERROR=1 pipenv run pandoc --metadata-file ../metadata.yml --metadata include-entry=.. \
      -F pandoc-include -f markdown -t markdown {{sections}} -o context.md

# Build a Slidy presentation from docs/presentations/NAME.md.
[working-directory('docs/build'), positional-arguments]
presentation name="introduction": prepare-docs
    case "$1" in ''|*[!a-zA-Z0-9_-]*) echo 'Use a presentation name containing only letters, numbers, _ or -.' >&2; exit 2;; esac
    mkdir -p presentations
    PANDOC_INCLUDE_NOT_FOUND_ERROR=1 pipenv run pandoc --metadata include-entry=../presentations --metadata plantuml-format=svg \
      --resource-path=.:../presentations:.. --include-in-header ../presentations/style.html \
      -F pandoc-include -F pandoc-plantuml --standalone -t slidy --slide-level=1 \
      "../presentations/$1.md" -o "presentations/$1.html"
    if [ -d plantuml-images ]; then cp -r plantuml-images presentations/; fi

# Build the Sphinx user manual as HTML into manual/build/html/.
build-manual:
    pipenv run sphinx-build -b html manual manual/build/html

# Run the test suite with pytest. Extra args go to pytest,
# e.g. `just test tests/test_cli.py -k version`.
test *args:
    pipenv run pytest {{args}}

# Type check with ty. Extra args go to ty check, e.g.
# `just typecheck src`.
typecheck *args:
    pipenv run ty check {{args}}

# Check any PlantUML source files under docs/.
lint-plantuml:
    find docs -type f -name '*.plantuml' -exec plantuml --check-syntax {} +

alias lint := lint-plantuml

# Serve generated documentation at http://localhost:4000/.
[working-directory('docs')]
serve:
    mkdir -p build
    pipenv run python -m http.server 4000 --directory build

# Fetch the research PDFs referenced by docs/vsm-research.md.
papers:
    bin/fetch-papers

# Remove generated documentation.
clean:
    rm -f docs/build/index.html docs/build/index.pdf docs/build/context.md
    rm -rf docs/build/plantuml-images docs/build/presentations docs/build/pdf
    rm -rf manual/build