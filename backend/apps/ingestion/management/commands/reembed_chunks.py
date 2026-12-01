"""Re-embed every chunk with the current embedding settings.

Changing EMBED_DOCUMENT_PREFIX or the embedding model invalidates the vectors
already stored: a query embedded one way cannot be compared with documents
embedded another. This clears and rebuilds them in one pass.

    python manage.py reembed_chunks --dry-run
    python manage.py reembed_chunks --ollama-url https://<pod>-11434.proxy.runpod.net

settings.py loads .env with override=True, so an OLLAMA_URL in the environment
would be ignored; the flag sets it on the settings object instead.
"""

import time

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.ingestion.embeddings import embed_all_chunks
from apps.ledger.models import Chunk


class Command(BaseCommand):
    help = "Clear and rebuild all chunk embeddings with the current settings."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--dry-run", action="store_true", help="report what would change")
        parser.add_argument("--batch-size", type=int, default=None)
        parser.add_argument("--ollama-url", default=None, help="embed through this Ollama instead")
        parser.add_argument("--document-prefix", default=None,
                            help="override EMBED_DOCUMENT_PREFIX for this pass")

    def handle(self, *args, **options) -> None:
        if options["ollama_url"]:
            settings.OLLAMA_URL = options["ollama_url"].rstrip("/")
        if options["document_prefix"] is not None:
            settings.EMBED_DOCUMENT_PREFIX = options["document_prefix"]

        total = Chunk.objects.count()
        self.stdout.write(
            f"{total} chunks · model {settings.OLLAMA_EMBED_MODEL} at {settings.OLLAMA_URL} · "
            f"document prefix {settings.EMBED_DOCUMENT_PREFIX!r} · "
            f"batch {options['batch_size'] or settings.EMBED_BATCH_SIZE}"
        )
        if options["dry_run"]:
            self.stdout.write("dry run: nothing changed")
            return

        started = time.time()
        Chunk.objects.update(embedding=None)
        embedded = embed_all_chunks(batch_size=options["batch_size"])
        elapsed = time.time() - started
        missing = Chunk.objects.filter(embedding__isnull=True).count()
        if missing:
            raise SystemExit(f"{missing} chunks still have no embedding")
        self.stdout.write(self.style.SUCCESS(
            f"re-embedded {embedded} chunks in {elapsed:.0f}s ({embedded / max(elapsed, 1):.1f}/s)"
        ))
