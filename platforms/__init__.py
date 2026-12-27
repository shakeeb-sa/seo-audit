
"""
SEO Auditor platform adapter package.

Platform adapters provide optional CMS- and e-commerce-specific
signals while preserving generic HTML extraction as the fallback.

Planned adapters:
    - base: Shared adapter protocol and extraction contract.
    - detector: CMS and e-commerce platform detection.
    - generic: Generic HTML fallback adapter.
    - wordpress: Public WordPress-specific signals.
    - woocommerce: Public WooCommerce product and commerce signals.
    - shopify: Public Shopify product, collection, blog and page signals.

This package initializer deliberately avoids importing adapter modules.
Each module is being introduced independently, so importing the package
does not depend on unfinished implementations.
"""

