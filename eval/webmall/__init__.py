"""Run TechScout on WebMall's offline shops (issue #312).

WebMall (arXiv 2508.13024) is a published benchmark of four WooCommerce shops run locally in Docker.
This package lets the scout's designs A and C search those shops without changing the scout:

* ``registry``: a temporary shop list handed to ``ShopSearch`` instead of ``config/scout-shops.json``;
* ``bridge``: a transport and resolver handed to ``SafeWeb`` so the local shops get stand-in https hosts;
* ``tasks``: WebMall's task file turned into buyer requests (answers kept out of the requests);
* ``score``: WebMall's own metrics (completion rate, precision, recall, F1) on the scout's offers;
* ``run``: the command line (``plan``, ``probe``, ``run``, ``score``). See docs/benchmarks.md.
"""
