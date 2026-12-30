Blackcoin More
=====================================
[![build and push docker images](https://github.com/BlackcoinDev/blackcoin-more/actions/workflows/build_push_docker_images.yml/badge.svg?branch=29.x)](https://github.com/BlackcoinDev/blackcoin-more/actions/workflows/build_push_docker_images.yml)

https://blackcoinmore.org

What is Blackcoin?
----------------

Blackcoin is a decentralised digital currency with near-instant transaction speeds and negligible transaction fees built upon Proof of Stake 3.2 (PoSV3, BPoS) as introduced by the Blackcoin development team.

What is Blackcoin More?
----------------

Blackcoin More is the name of open source software which enables use of the Blackcoin protocol.
It connects to the Blackcoin peer-to-peer network to download and fully
validate blocks and transactions. It also includes a wallet and graphical user
interface, which can be optionally built.

For more information, as well as an immediately usable, binary version of
the Blackcoin More software, see https://blackcoinmore.org.

License
-------

Blackcoin More is released under the terms of the MIT license. See [COPYING](COPYING) for more
information or see https://opensource.org/licenses/MIT.

Development Process
-------------------

Active development takes place on `v29.x-dev` (see `doc/build-*.md` for build instructions), while release branches (`28.x`, `29.x`) are regularly built and tested. [Tags](https://github.com/BlackcoinDev/blackcoin-more/tags) are created
regularly to indicate new official release versions of Blackcoin More.

The contribution workflow is described in [CONTRIBUTING.md](CONTRIBUTING.md)
and useful hints for developers can be found in [doc/developer-notes.md](doc/developer-notes.md).

The best place to get started is to join Blackcoin Discord: https://discord.blackcoin.nl

Testing
-------

Testing and code review might be the bottleneck for development. Please help out by testing
other people's pull requests, and remember this is a security-critical project where any mistake might cost people
lots of money.

### Automated Testing

Developers are strongly encouraged to write [unit tests](src/test/README.md) for new code, and to
submit new unit tests for old code. Unit tests can be compiled and run
(assuming they weren't disabled during the generation of the build system) with: `ctest`. Further details on running
and extending unit tests can be found in [/src/test/README.md](/src/test/README.md).

There are also [regression and integration tests](test), written
in Python.
These tests can be run (if the [test dependencies](/test) are installed) with: `build/test/functional/test_runner.py`
(assuming `build` is your build directory).

GitHub Actions workflows build release binaries for Linux, Windows, and macOS as well as multi-arch Docker images on a regular schedule and via manual workflow dispatch.

### Manual Quality Assurance (QA) Testing

Changes should be tested by somebody other than the developer who wrote the
code. This is especially important for large or high-risk changes. It is useful
to add a test plan to the pull request description if testing the changes is
not straightforward.

Translations
------------

Changes to translations as well as new translations can be submitted to
[Blackcoin More's Transifex page](https://www.transifex.com/BlackcoinQT/BlackcoinMore/).

Translations might be periodically pulled from Transifex and merged into the git repository. See the
[translation process](doc/translation_process.md) for details on how this works.

Branches
-------

### v29.x-dev
The default branch for active Blackcoin More 29.x development and upstream merges. Pull requests targeting new 29.x changes should be made here.

### 29.x
The release branch for Blackcoin More 29.x. Contains clean, tested release code (without `agent/` development notes or rolling pre-release automation).

### v28.x-dev
The development branch for Blackcoin More 28.x maintenance and backports.

### 28.x
The stable release branch for Blackcoin More 28.x. It contains stable and functional code that has been thoroughly tested and reviewed.

### 26.x
The legacy release branch for Blackcoin More 26.x (being phased out).
