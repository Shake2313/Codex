.PHONY: all

all:
	@if [ -z "$(PDF)" ]; then echo "Usage: make all PDF=input.pdf"; exit 1; fi
	./run.sh $(PDF)
