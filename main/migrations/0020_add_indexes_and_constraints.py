# Generated migration for performance and data integrity improvements

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0019_auto_20181115_1509'),  # Update with your latest migration
    ]

    operations = [
        # Add indexes to Component model for performance
        migrations.AlterField(
            model_name='component',
            name='name',
            field=models.CharField(max_length=100, db_index=True),
        ),
        migrations.AlterField(
            model_name='component',
            name='stars',
            field=models.IntegerField(default=0, null=True, db_index=True),
        ),
        migrations.AlterField(
            model_name='component',
            name='downloads',
            field=models.BigIntegerField(default=0, null=True, db_index=True),
        ),
        migrations.AlterField(
            model_name='component',
            name='modified_time',
            field=models.DateTimeField(null=True, db_index=True),
        ),
        
        # Add composite indexes
        migrations.AddIndex(
            model_name='component',
            index=models.Index(fields=['-stars'], name='comp_stars_desc_idx'),
        ),
        migrations.AddIndex(
            model_name='component',
            index=models.Index(fields=['-downloads'], name='comp_downloads_desc_idx'),
        ),
        migrations.AddIndex(
            model_name='component',
            index=models.Index(fields=['-modified_time'], name='comp_modified_desc_idx'),
        ),
        
        # Add unique constraint to Tag to prevent duplicates
        migrations.AlterField(
            model_name='tag',
            name='name',
            field=models.CharField(max_length=100, unique=True, db_index=True),
        ),
        
        # Add unique constraint to Contributor to prevent duplicates
        migrations.AlterField(
            model_name='contributor',
            name='username',
            field=models.CharField(max_length=100, unique=True, db_index=True),
        ),
        
        # Add ordering to models
        migrations.AlterModelOptions(
            name='tag',
            options={'ordering': ['name']},
        ),
        migrations.AlterModelOptions(
            name='contributor',
            options={'ordering': ['username']},
        ),
    ]
