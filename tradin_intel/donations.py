"""Public donation wallet metadata for the Tradin Market Intel dashboard.

These are intentionally public receiving addresses. Never place private keys or
seed phrases in this module or in the repository.
"""

DONATION_WALLETS = (
    {
        "title": "Bitcoin (BTC)",
        "asset": "BTC",
        "network": "Bitcoin Mainnet · Legacy (P2PKH)",
        "address": "14KrkjyWvtyTYmsShmfK9KprjqmyKkvZDG",
        "notice": "أرسل BTC عبر شبكة Bitcoin Mainnet فقط. هذا عنوان Legacy ولا يستقبل تحويلات Lightning.",
        "reference_label": "",
        "reference_url": "",
    },
    {
        "title": "USDT · Ethereum",
        "asset": "USDT",
        "network": "Ethereum Mainnet · ERC-20",
        "address": "0xd3d41db7c8941f3d8d3d975baa89abecac5aa266",
        "notice": "أرسل USDT عبر Ethereum Mainnet (ERC-20) فقط. عقد USD₮ الرسمي على Ethereum هو 0xdAC17F958D2ee523a2206206994597C13D831ec7.",
        "reference_label": "التحقق من عقد USD₮ على Etherscan",
        "reference_url": "https://etherscan.io/token/0xdac17f958d2ee523a2206206994597c13d831ec7",
    },
    {
        "title": "USDT · BNB Smart Chain",
        "asset": "USDT",
        "network": "BNB Smart Chain · BEP-20",
        "address": "0xd3d41db7c8941f3d8d3d975baa89abecac5aa266",
        "notice": "أرسل USDT عبر BNB Smart Chain (BEP-20) فقط. تحقّق من أن منصة الإرسال تستخدم Binance-Peg BSC-USD بالعقد 0x55d398326f99059fF775485246999027B3197955.",
        "reference_label": "التحقق من توكن BSC-USD على BscScan",
        "reference_url": "https://bscscan.com/token/0x55d398326f99059ff775485246999027b3197955",
    },
    {
        "title": "USDT · Solana",
        "asset": "USDT",
        "network": "Solana Mainnet · SPL",
        "address": "HvM5rvjbZZe5WfU63uMS2WJfPVDiKNDjVCNY844CDsxV",
        "notice": "أرسل USDT عبر Solana (SPL) فقط، وليس SOL. تحقق من دعم حساب التوكن المرتبط (ATA) لهذا العنوان أو إنشائه ضمن التحويل. معرّف USD₮ الرسمي على Solana هو Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB.",
        "reference_label": "التحقق من Mint الرسمي لـ USD₮ على Solana",
        "reference_url": "https://explorer.solana.com/address/Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
    },
)
