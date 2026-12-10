.PHONY: update rollback-images
update:
	./scripts/deploy-oci.sh --update

rollback-images:
	./scripts/deploy-oci.sh --rollback-images
