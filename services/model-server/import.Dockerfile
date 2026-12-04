# Carrier image for the fine-tuned model: one GGUF file and its checksum, nothing else.
# Built by scripts/import_model.sh from a temporary folder that holds only those two files
# (the model is never part of the repository), pushed to the local registry, and used once by
# the Job in k8s/jobs/model-import to copy the file onto the model-store volume.
#
#   docker build -f services/model-server/import.Dockerfile -t localhost:5000/model-import:<tag> <folder>
FROM busybox:1.37.0
COPY --chown=10001:10001 scorer.gguf scorer.gguf.sha256 /model/
USER 10001
CMD ["ls", "-l", "/model"]
