"""Claude, for those who have switched it on.

==========================  ====================================================
:mod:`~.facts`              What Claude is asked about, and one request.
:mod:`~.cleaning`           Puts a request together. Nothing else decides what may go.
:mod:`~.redaction`          Takes secrets and folders out of a text.
:mod:`~.prompts`            What Claude is told about its job.
:mod:`~.request`            All of that as one request, and what it can cost.
:mod:`~.standing`           That somebody lets such requests go unread, and what exactly.
:mod:`~.anthropic_planner`  Sends one, within a time and a sum of money.
:mod:`~.last_word`          What came of the last one, and what follows from that.
:mod:`~.plan_draft`         What Claude may answer, and what Cortex makes of it.
:mod:`~.addresses`          Which pages a suggestion may open.
:mod:`~.client`             Every reason why there is no answer.
==========================  ====================================================

The two ways in which a request gets out are in :mod:`cortex.services.claude`, and the requests that
somebody reads first in :mod:`cortex.services.asking`. Whom Claude can be asked through, and what it
costs there, is in :mod:`cortex.libs.llm`. What it has cost is kept with the other limit, in
:mod:`cortex.link.service`, because both hold on all Macs, and what went is kept for a week in
:mod:`cortex.storage.went_store`.
"""
