from pydantic import BaseModel, Field, EmailStr


class ProfileUpdate(BaseModel):
    billing_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=60)
    address_line1: str | None = Field(default=None, max_length=200)
    address_line2: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=120)
    country: str = Field(default="Lesotho", min_length=2, max_length=120)
    company_registration_number: str | None = Field(default=None, max_length=120)
    tax_number: str | None = Field(default=None, max_length=120)
