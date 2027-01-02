from pydantic import BaseModel, EmailStr, Field


class WebmailContact(BaseModel):
    email: EmailStr
    name: str = Field(default="", max_length=255)


class WebmailBusinessPin(BaseModel):
    email: EmailStr
    pinned: bool = True


class WebmailBusinessNote(BaseModel):
    email: EmailStr
    text: str = Field(min_length=1, max_length=2000)


class WebmailBusinessTask(BaseModel):
    email: EmailStr
    text: str = Field(min_length=1, max_length=1000)
    due_at: str = Field(default="", max_length=64)


class WebmailBusinessChat(BaseModel):
    email: EmailStr
    text: str = Field(min_length=1, max_length=4000)


class ExternalContact(BaseModel):
    email: EmailStr
    name: str = Field(default="", max_length=255)
