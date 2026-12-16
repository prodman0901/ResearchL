"""Which roles get a tailored resume (kept dependency-free so the email sender can use it)."""
import re

PM_TYPES = {"PM", "Senior/Lead PM"}
INDIA_OR_REMOTE = re.compile(
    r"\bindia\b|bengaluru|bangalore|mumbai|navi mumbai|thane|delhi|\bncr\b|gurgaon|gurugram|noida|ghaziabad|faridabad|hyderabad|"
    r"secunderabad|pune|chennai|kolkata|ahmedabad|jaipur|kochi|cochin|trivandrum|thiruvananthapuram|chandigarh|mohali|indore|"
    r"nagpur|coimbatore|lucknow|bhubaneswar|vadodara|surat|visakhapatnam|mysuru|mysore|remote|work from home|\bwfh\b|anywhere", re.I)


def wanted(role_type, text, source):
    """Every product role (the India/remote limit was lifted)."""
    if role_type not in PM_TYPES:
        return False
    return True                    # every product role, any country
