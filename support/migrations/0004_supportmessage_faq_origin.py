# Generated manually for FAQ support reply origin fields

import django.db.models.deletion
from django.db import migrations, models


def backfill_hours_auto_origin(apps, schema_editor):
    SupportMessage = apps.get_model('support', 'SupportMessage')
    SupportMessage.objects.filter(is_auto_reply=True).update(message_origin='hours_auto')


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('faqs', '0001_initial'),
        ('support', '0003_support_auto_reply'),
    ]

    operations = [
        migrations.AddField(
            model_name='supportmessage',
            name='message_origin',
            field=models.CharField(
                choices=[
                    ('human', 'Human'),
                    ('hours_auto', 'Hours auto-reply'),
                    ('faq', 'FAQ reply'),
                ],
                db_index=True,
                default='human',
                help_text='Source of the message: human, hours auto-reply, or FAQ selection.',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='supportmessage',
            name='faq_question',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='support_messages',
                to='faqs.faqquestion',
            ),
        ),
        migrations.AddField(
            model_name='supportmessage',
            name='client_request_id',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Client idempotency key for FAQ selections (customer messages).',
                max_length=128,
            ),
        ),
        migrations.AddConstraint(
            model_name='supportmessage',
            constraint=models.UniqueConstraint(
                condition=(
                    models.Q(client_request_id__gt='')
                    & models.Q(sender_type='customer')
                ),
                fields=('conversation', 'client_request_id'),
                name='support_msg_customer_client_request_uniq',
            ),
        ),
        migrations.RunPython(backfill_hours_auto_origin, noop_reverse),
    ]
