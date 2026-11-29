from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from documents.supabase_storage import PrivateSupabaseStorage


class Command(BaseCommand):
    help = "Check Supabase bucket connectivity without uploading or deleting files."

    def handle(self, *args, **options):
        if not isinstance(default_storage, PrivateSupabaseStorage):
            raise CommandError("Select Supabase with DJANGO_DOCUMENT_STORAGE=supabase first.")
        try:
            default_storage.check_connection()
        except OSError:
            raise CommandError(
                "Supabase bucket check failed. Check endpoint and S3 credentials."
            ) from None
        self.stdout.write("Supabase bucket is reachable. Confirm its Public setting remains off.")
