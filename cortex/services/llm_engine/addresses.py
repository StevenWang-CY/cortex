"""Which pages a suggestion of Claude's may open, and what is an address in what it writes.

Nobody has looked up an address that Claude names. It may lead nowhere, or into this house, and a
file on the screen may have talked Claude into it, so that whoever is behind that address learns what
else is in it. So a button opens only the sites below, and of those only what the people write whose
site it is. For everything else there is a search, which shows all of its words and finds the page if
there is one.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final
from urllib.parse import unquote

SITES: Final = frozenset(
    """
    docs.python.org peps.python.org packaging.python.org typing.python.org pip.pypa.io
    setuptools.pypa.io docs.astral.sh python-poetry.org docs.conda.io mypy.readthedocs.io
    microsoft.github.io black.readthedocs.io pylint.readthedocs.io docs.pytest.org
    docs.djangoproject.com django-rest-framework.org flask.palletsprojects.com
    jinja.palletsprojects.com werkzeug.palletsprojects.com click.palletsprojects.com
    fastapi.tiangolo.com docs.pydantic.dev pydantic.dev starlette.dev uvicorn.dev
    requests.readthedocs.io python-httpx.org docs.aiohttp.org docs.celeryq.dev docs.scrapy.org
    docs.sqlalchemy.org alembic.sqlalchemy.org

    numpy.org pandas.pydata.org docs.scipy.org matplotlib.org seaborn.pydata.org scikit-learn.org
    pytorch.org docs.pytorch.org tensorflow.org keras.io docs.jax.dev docs.jupyter.org
    ipython.readthedocs.io networkx.org docs.sympy.org docs.opencv.org pillow.readthedocs.io
    docs.polars.io plotly.com docs.bokeh.org docs.dask.org docs.ray.io spacy.io docs.streamlit.io

    developer.mozilla.org tc39.es html.spec.whatwg.org drafts.csswg.org w3.org web.dev
    developer.chrome.com nodejs.org typescriptlang.org docs.npmjs.com pnpm.io yarnpkg.com
    docs.deno.com bun.com eslint.org typescript-eslint.io prettier.io babeljs.io webpack.js.org
    vite.dev rollupjs.org esbuild.github.io vitest.dev jestjs.io playwright.dev docs.cypress.io
    testing-library.com storybook.js.org react.dev reactrouter.com reactnative.dev docs.expo.dev
    nextjs.org vuejs.org router.vuejs.org nuxt.com angular.dev svelte.dev docs.astro.build
    remix.run electronjs.org expressjs.com fastify.dev docs.nestjs.com socket.io graphql.org
    trpc.io redux.js.org tanstack.com rxjs.dev d3js.org threejs.org chartjs.org mui.com zod.dev
    lodash.com axios.rest api.jquery.com tailwindcss.com getbootstrap.com sass-lang.com

    doc.rust-lang.org clippy.rust-lang.org rust-lang.github.io tokio.rs go.dev pkg.go.dev
    docs.oracle.com dev.java maven.apache.org docs.gradle.org docs.junit.org docs.spring.io
    spring.io hibernate.org kotlinlang.org docs.scala-lang.org learn.microsoft.com
    code.visualstudio.com en.cppreference.com isocpp.github.io gcc.gnu.org clang.llvm.org llvm.org
    cmake.org swift.org docs.swift.org developer.apple.com php.net getcomposer.org docs.phpunit.de
    laravel.com symfony.com developer.wordpress.org docs.ruby-lang.org guides.rubyonrails.org
    api.rubyonrails.org docs.rubocop.org lua.org docs.julialang.org elixir-lang.org erlang.org
    clojure.org ocaml.org dart.dev api.flutter.dev docs.flutter.dev perldoc.perl.org ziglang.org

    git-scm.com docs.github.com docs.gitlab.com gnu.org man7.org pubs.opengroup.org shellcheck.net
    zsh.sourceforge.io fishshell.com docs.brew.sh neovim.io vimhelp.org docs.kernel.org systemd.io
    docs.docker.com kubernetes.io helm.sh developer.hashicorp.com docs.ansible.com nginx.org
    httpd.apache.org docs.aws.amazon.com docs.cloud.google.com cloud.google.com
    developers.google.com firebase.google.com developers.cloudflare.com docs.sentry.io grafana.com
    prometheus.io opentelemetry.io selenium.dev docs.stripe.com platform.claude.com

    postgresql.org dev.mysql.com mariadb.com sqlite.org duckdb.org redis.io mongodb.com elastic.co
    prisma.io orm.drizzle.team kafka.apache.org spark.apache.org airflow.apache.org
    arrow.apache.org rabbitmq.com rfc-editor.org datatracker.ietf.org json-schema.org yaml.org
    spec.openapis.org swagger.io grpc.io protobuf.dev

    doc.qt.io docs.unity.com docs.unity3d.com docs.godotengine.org docs.vulkan.org docs.arduino.cc
    docs.espressif.com mathworks.com reference.wolfram.com latex-project.org overleaf.com
    typst.app docs.mathjax.org

    cp-algorithms.com usaco.guide
    """.split()
)
"""Of those who make a thing, and textbooks, without ``www.``. On none of them can a stranger see
who has come and with which words."""
_BY_STRANGERS: Final = re.compile(
    r"/(?:~|(?:answers|community|discuss(?:ions)?|forums?|matlabcentral|people|play(?:ground)?(?:\.html)?"
    r"|profiles?|questions|repl|u|users?)(?:/|$))",
    re.IGNORECASE,
)
"""There anybody can write, or leave a program that runs as soon as the page is open."""
_ONLY: Final[Mapping[str, re.Pattern[str]]] = {
    "grafana.com": re.compile(r"/docs/.*"),
    "overleaf.com": re.compile(r"/learn(?:/.*)?"),
    "pkg.go.dev": re.compile(r"/(?:golang\.org/x/.*|[^./]+(?:/[^.]*)?)"),
    "typst.app": re.compile(r"/docs(?:/.*)?"),
}
"""Of these no more than that is written by them. With Go, what has a site in its name is somebody
else's."""

_LONGEST: Final = 500
_PAGE: Final = re.compile(
    r"https://(?P<site>[a-z0-9.-]+)(?P<path>(?:/(?!/)[\w.~%!$&'()*+,;=:@-]*)*)",
    re.IGNORECASE | re.ASCII,
)
"""Without a name, a port and a question mark. What stands behind one can be anything, and without
it the page is often another."""
_PLAIN: Final = re.compile(r"[\w.:-]+", re.ASCII)


def known_page(address: str) -> str | None:
    """The address as it is opened, if it is one of a site that is known here."""

    page, _, part = address.strip().partition("#")
    found = _PAGE.fullmatch(page)
    if found is None or len(address) > _LONGEST or _bare(found["site"]) not in SITES:
        return None
    site, path = _bare(found["site"]), unquote(found["path"])
    if ".." in path.split("/") or _BY_STRANGERS.search(path):
        return None
    if site in _ONLY and not _ONLY[site].fullmatch(path):
        return None
    # A part of the page that is not named plainly is left out. It is the same page without it.
    anchor = f"#{part}" if _PLAIN.fullmatch(part) else ""
    return f"https://{found['site'].lower()}{found['path'] or '/'}{anchor}"


def _bare(site: str) -> str:
    return site.lower().removeprefix("www.")


# -- in a text --------------------------------------------------------------

_NAME: Final = r"[\w-]+(?:\.[\w-]+)*"
_ENDINGS: Final = (
    "com|net|org|edu|gov|biz|io|ai|dev|co|tv|us|uk|de|fr|es|nl|be|ch|eu|se|dk|pl|cz|ru|ua|tr|cn|jp"
    "|kr|br|mx|au|nz|ca|za|xyz|site|online|shop|club|website|cloud|tech|icu|vip"
)
_FILES: Final = "[jt]sx?|json|html?|css|py|rb|rs|go|php|md|txt|ya?ml|toml|sh"
_ADDRESS: Final = re.compile(
    rf"[a-z][a-z0-9+.-]{{0,15}}:/+(?:[^\s/@]{{0,64}}@)?(?P<whole>{_NAME})"
    rf"|[^\s@]{{1,64}}@(?P<mail>{_NAME}\.[a-z]{{2,}})"
    rf"|(?<![\w.-])(?P<www>www\.{_NAME})"
    rf"|(?<![\w.-])(?P<bare>{_NAME}\.(?:{_ENDINGS}))(?![\w(-]|\.\w)"
    rf"|(?<![\w.-])(?P<path>{_NAME}\.(?!(?:{_FILES})\b)[^\W\d_]{{2,}})/\w"
    r"|(?<![\w.-])(?P<numbers>\d{1,3}(?:\.\d{1,3}){3})(?![\w-]|\.\d)",
    re.IGNORECASE,
)
"""Whatever somebody could type into a browser. ``parser.py`` and ``asyncio.run`` are written like
one and are none. So without a path behind it only the usual endings count."""


def sites_in(text: str) -> frozenset[str]:
    """The sites that a text names, in whatever way."""

    found = _ADDRESS.finditer(text.replace("\u3002", "."))
    return frozenset(_bare(next(filter(None, match.groups()))) for match in found)


_SAYS_NOTHING: Final = frozenset(
    "about and docs documentation for from guide how manual page reference the with".split()
)


def fits(name: str, address: str) -> bool:
    """Whether the address of a page bears out what it is said to be called: "re.match in the Python
    docs".

    Every word of the name has to stand in it, but for those that say nothing. Somebody who sees the
    card could not tell which of the two is wrong, and believes the name.
    """

    site, _, path = address.partition("://")[2].lower().partition("/")
    has = f"{_bare(site).rpartition('.')[0]}/{path}"
    versions = re.findall(r"\d+(?:\.\d+)+", name)
    words = set(re.findall(r"[^\W_]{3,}", name.lower())) - _SAYS_NOTHING
    return (
        bool(words)
        and sites_in(name) <= {_bare(site)}
        and all(said in has for said in (*versions, *words))
    )


__all__ = ["SITES", "fits", "known_page", "sites_in"]
