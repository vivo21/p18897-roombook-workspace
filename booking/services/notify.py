"""Mail stub: local development never opens an SMTP connection.

The task keeps the notification seam in this module.  Tests replace it with
``ConsoleMailer`` and assert on the returned dictionary; no real e-mail is
ever sent and no external credential is used.
"""


class ConsoleMailer:
    """Collect messages in memory instead of sending them."""

    def __init__(self):
        self.sent = []

    def send(self, to, subject, body):
        message = {
            "to": list(to),
            "subject": subject,
            "body": body,
            "sent": True,
        }
        self.sent.append(message)
        return message


def cancel_notice(booking):
    """Send a cancellation notice through the local console stub."""
    mailer = ConsoleMailer()
    recipient = booking.get("employee_email") or "unknown@example.invalid"
    subject = "会议室预约已取消"
    body = "预约 %s 已取消" % booking.get("title", "")
    return mailer.send([recipient], subject, body)
