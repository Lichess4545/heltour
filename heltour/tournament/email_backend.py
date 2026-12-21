from django.core.mail.backends.smtp import EmailBackend

from heltour.tournament import metrics


class CountingEmailBackend(EmailBackend):
    def send_messages(self, email_messages):
        try:
            sent = super().send_messages(email_messages)
        except Exception:
            metrics.EMAILS.labels("error").inc(len(email_messages))
            raise
        metrics.EMAILS.labels("sent").inc(sent)
        return sent
