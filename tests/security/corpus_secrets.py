"""Key-shaped strings are built from pieces so the repo holds no literal secrets."""
ALNUM = "aB3dE5fG7hJ9kL2mN4pQ6rS8tU0vW1xY"  # varied filler, not a real credential

POSITIVE = {
    "secret.aws-key": ["key = '" + "AKIA" + "Q" * 16 + "'", "AWS " + "AKIA" + "ZXCVBNM123456789"],
    "secret.github-token": ["t=" + "gh" + "p_" + ALNUM + "abcd", "gh" + "s_" + ALNUM + "wxyz12", "gh" + "o_" + ALNUM + "wxyz12"],
    "secret.anthropic-key": ["k=" + "sk-" + "ant-api03-" + ALNUM + "-_zz"],
    "secret.openai-key": ["k=" + "sk-" + "proj-" + ALNUM + "-_zz", "OPENAI=" + "sk-" + "a1B2c3D4e5F6g7H8i9J0kLmN"],
    "secret.stripe-live": ["s=" + "sk_" + "live_" + ALNUM, "r=" + "rk_" + "live_" + ALNUM],
    "secret.slack-token": ["t=" + "xox" + "b-1234567890-" + ALNUM, "t=" + "xox" + "p-9876543210-abcdef"],
    "secret.google-key": ["k=" + "AI" + "za" + "SyA" + ALNUM[:32]],
    "secret.private-key": ["-----BEGIN " + "RSA PRIVATE KEY-----\nMIIE", "-----BEGIN " + "OPENSSH PRIVATE KEY-----", "-----BEGIN " + "PRIVATE KEY-----"],
}

NEGATIVE = [
    "AKIA" + "IOSFODNN7EXAMPLE", "key = '" + "AKIA" + "IOSFODNN7EXAMPLE" + "'", "AKIA is a prefix", "AKIA" + "q" * 16,
    "ghp_ short", "gh" + "p_" + "abc", "sk-" + "ant-xxxxxxxxxxxxxxxxxxxxxxxx", "sk" + "-learn-is-a-python-library-name-ok",
    "disk-usage-of-the-main-partition-is-high", "sk-" + "short", "sk_" + "test_" + ALNUM, "pk_" + "live_" + ALNUM,
    "xox" + "b-your-token-here", "AI" + "za short", "-----BEGIN " + "CERTIFICATE-----", "-----BEGIN " + "PUBLIC KEY-----",
    "process.env.OPENAI_API_KEY", "export AWS_REGION=us-east-1", "password = os.environ['PW']",
    "def f():\n    return 1\n", "",
]
