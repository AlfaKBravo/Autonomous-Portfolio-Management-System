.PHONY: run test docker
run:
	PYTHONPATH=src python -m apms
test:
	pip install -r requirements.txt && python -m pytest -q
docker:
	docker build -t apms . && docker run --rm apms
