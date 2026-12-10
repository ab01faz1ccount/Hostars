from django.db import models


class Guest(models.Model):
    first_name = models.CharField("نام", max_length=60)
    last_name = models.CharField("نام خانوادگی", max_length=60)
    email = models.EmailField("ایمیل", blank=True)
    phone = models.CharField("تلفن", max_length=30, blank=True)
    national_id = models.CharField(
        "کد ملی یا شماره گذرنامه",
        max_length=30,
        blank=True,
        help_text="اختیاری.",
    )
    notes = models.TextField("یادداشت", blank=True)
    created_at = models.DateTimeField("تاریخ ثبت", auto_now_add=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        indexes = [models.Index(fields=["last_name", "first_name"])]
        verbose_name = "مهمان"
        verbose_name_plural = "مهمانان"

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"
