from django.db import models

class S3FileManager(models.Model):
    """
    This model isn't for storing files in DB, but rather to hold
    configuration or logs related to S3 operations if needed.
    """
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "S3 File Manager"
        verbose_name_plural = "S3 File Manager"
