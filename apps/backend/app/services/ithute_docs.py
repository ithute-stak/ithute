"""Bind iMail documents to the configured Java totals worker."""

import httpx as httpx
from app.services.engine_runtime import JAVA_WORKER_URL
from app.services.mail_business import documents
from app.services.imail_pdf import BusinessPDF as BusinessPDF, logo_image as logo_image

KINDS = documents.KINDS
Money = documents.Money
Label = documents.Label
Layout = documents.Layout
ShortText = documents.ShortText
Line = documents.Line
Stationery = documents.Stationery
foreground = documents.foreground
PrintDetails = documents.PrintDetails
Document = documents.Document
money = documents.money
payment_receipt = documents.payment_receipt
_render = documents._render


def totals(doc):
    return documents.totals(doc, worker_url=JAVA_WORKER_URL)


def render(doc, sender, *, draft=False):
    return documents.render(doc, sender, totals=totals, draft=draft)
