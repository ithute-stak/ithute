"""Ithute bindings and compatibility exports for iMail."""

import asyncio as asyncio
import json as json
import logging as logging
import os as os
import re as re
import time as time
from datetime import datetime as datetime
from datetime import timedelta as timedelta
from datetime import timezone as timezone

import httpx as httpx
from fastapi import HTTPException as HTTPException
from sqlalchemy import select as select
from sqlalchemy.exc import IntegrityError as IntegrityError

from app.db.session import Base, SessionLocal
from app.models.mail import Mailbox, MailboxStatus
from app.services import imail_archive as store
from app.services import ithute_docs as docs
from app.services.imail_push import lifespan as push_lifespan
from app.services.mail_workflows import bind_business_checkout as _bind_checkout

_bound = _bind_checkout(
    Base=Base,
    Mailbox=Mailbox,
    MailboxStatus=MailboxStatus,
    SessionLocal=lambda *args, **kwargs: SessionLocal(*args, **kwargs),
    docs=docs,
    push_lifespan=push_lifespan,
    store=store,
    call_binding=lambda *args, **kwargs: binding(*args, **kwargs),
    call_request=lambda *args, **kwargs: request(*args, **kwargs),
)
jobs = _bound.jobs
FileKind = _bound.FileKind
TERMINAL = _bound.TERMINAL
ROOT = _bound.ROOT
logger = _bound.logger
Command = _bound.Command
binding = _bound.binding
available = _bound.available
request = _bound.request
matches = _bound.matches
examine = _bound.examine
execute = _bound.execute
reconcile = _bound.reconcile
document = _bound.document
tick = _bound.tick
worker = _bound.worker
lifespan = _bound.lifespan
