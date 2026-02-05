import requests
from typing import Dict, List, Optional
from datetime import datetime, timedelta
import imaplib
import email
from email.header import decode_header
import logging
import re

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# Email configuration
EMAIL_CONFIG = {
    'user': 'catch-all@elitedodgers.com',
    'password': 'rjn6hqx!XZK6tyj-gzy',
    'hostname': 'mail.automatiq.email',
    'imap_port': 993,
    'smtp_port': 465,
    'connection_type': 'ssl/tls'
}

# Gmail folders to search for order confirmations
FOLDERS_TO_SEARCH = [
    'INBOX',
    '[Gmail]/All Mail',
    'Purchases',
    'Orders',
    'Receipts'
]

params = {
            # "has_match": "false",  # Only unmatched
            # "is_pending": "no" ,
            "date_from": '2026-02-02',
            "date_to":   '2026-02-05',
            "page_size": 10000
        }


def extract_credit_card_info(text: str) -> Dict:
    """Extract credit card type and last 4 digits from email text."""
    patterns = [
        r'(MasterCard|Visa|American Express|Amex|Discover|Diners Club|JCB)\s*[-–]\s*Ending\s*[xX]?(\d{4})',
        r'(MasterCard|Visa|American Express|Amex|Discover|Diners Club|JCB)\s*ending\s*(?:in\s*)?[xX]?(\d{4})',
        r'Payment\s*Method\s*:?\s*(MasterCard|Visa|American Express|Amex|Discover|Diners Club|JCB)\s*[-–]?\s*[xX]?(\d{4})',
        r'(MasterCard|Visa|American\s*Express|Amex|Discover|Diners\s*Club|JCB)(?:&nbsp;)*(?:&mdash;|[-–—])(?:&nbsp;)*(\d{4})',
        r'Card\s*:?\s*\*+\s*\*+\s*\*+\s*(\d{4})',
        r'[xX*]{4}[-\s]?[xX*]{4}[-\s]?[xX*]{4}[-\s]?(\d{4})',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            if len(match.groups()) == 2:
                card_type = match.group(1).strip()
                last_4 = match.group(2).strip()
            else:
                last_4 = match.group(1).strip()
                card_type = None
            
            if card_type:
                card_type_lower = card_type.lower()
                if 'master' in card_type_lower:
                    card_type = 'MasterCard'
                elif 'visa' in card_type_lower:
                    card_type = 'Visa'
                elif 'amex' in card_type_lower or 'american' in card_type_lower:
                    card_type = 'American Express'
                elif 'discover' in card_type_lower:
                    card_type = 'Discover'
                elif 'diners' in card_type_lower:
                    card_type = 'Diners Club'
                elif 'jcb' in card_type_lower:
                    card_type = 'JCB'
            
            return {'type': card_type, 'last4': last_4}
    
    return {}


def get_credit_card_from_email(order_number: str, email_address: str, created_date: str, verbose: bool = False, search_all_folders: bool = False) -> Dict:
    """
    Extract credit card from order confirmation email using server-side filtering.
    Returns: {'found': True, 'card_type': 'MasterCard', 'last4': '9654'} or {'found': False, 'error': '...'}
    """
    try:
        created_dt = datetime.fromisoformat(created_date.replace('Z', '+00:00'))
        imap_date = created_dt.date().strftime("%d-%b-%Y")
        
        if verbose:
            print(f"🔎 Searching: Order {order_number} | Email {email_address} | Date {imap_date}")
        
        mail = imaplib.IMAP4_SSL(EMAIL_CONFIG['hostname'], EMAIL_CONFIG['imap_port'])
        mail.login(EMAIL_CONFIG['user'], EMAIL_CONFIG['password'])
        
        if search_all_folders:
            status, folder_list = mail.list()
            folders = []
            if status == 'OK':
                for folder_entry in folder_list:
                    parts = folder_entry.decode().split('"')
                    if len(parts) >= 3:
                        folders.append(parts[-2])
            if verbose:
                print(f"📁 Searching ALL folders ({len(folders)} total)")
        else:
            folders = FOLDERS_TO_SEARCH
            if verbose:
                print(f"📁 Searching Purchases folders ({len(folders)} total)")
        
        search_criteria = f'(TO "{email_address}" ON {imap_date})'
        
        for folder_name in folders:
            try:
                status, _ = mail.select(f'"{folder_name}"', readonly=True)
                if status != 'OK':
                    continue
                
                status, message_numbers = mail.search(None, search_criteria)
                if status != 'OK' or not message_numbers[0]:
                    continue
                
                message_ids = message_numbers[0].split()
                
                for msg_num in message_ids:
                    try:
                        status, msg_data = mail.fetch(msg_num, '(BODY.PEEK[])')
                        if status != 'OK':
                            continue
                        
                        email_message = email.message_from_bytes(msg_data[0][1])
                        
                        subject = ""
                        if email_message["Subject"]:
                            decoded = decode_header(email_message["Subject"])[0]
                            if isinstance(decoded[0], bytes):
                                subject = decoded[0].decode(decoded[1] or 'utf-8', errors='ignore')
                            else:
                                subject = str(decoded[0])
                        
                        from_addr = email_message.get("From", "")
                        
                        body = ""
                        if email_message.is_multipart():
                            for part in email_message.walk():
                                content_type = part.get_content_type()
                                if content_type == "text/plain":
                                    try:
                                        payload = part.get_payload(decode=True)
                                        if payload:
                                            body += payload.decode('utf-8', errors='ignore')
                                    except Exception:
                                        pass
                                elif content_type == "text/html":
                                    try:
                                        payload = part.get_payload(decode=True)
                                        if payload:
                                            html = payload.decode('utf-8', errors='ignore')
                                            if not body or len(html) > len(body):
                                                body = html
                                    except Exception:
                                        pass
                        else:
                            try:
                                payload = email_message.get_payload(decode=True)
                                if payload:
                                    body = payload.decode('utf-8', errors='ignore')
                            except Exception:
                                body = str(email_message.get_payload())
                        
                        if order_number in body or order_number in subject:
                            credit_card_info = extract_credit_card_info(body)
                            
                            if credit_card_info:
                                result = {
                                    'found': True,
                                    'card_type': credit_card_info.get('type'),
                                    'last4': credit_card_info.get('last4'),
                                    'email_subject': subject,
                                    'email_from': from_addr,
                                    'folder': folder_name
                                }
                                
                                if verbose:
                                    print(f"✅ Found in {folder_name}! Card: {result['card_type']} ending {result['last4']}")
                                
                                mail.close()
                                mail.logout()
                                return result
                            else:
                                if verbose:
                                    print(f"⚠ Order found but no credit card info in email")
                                mail.close()
                                mail.logout()
                                return {
                                    'found': True,
                                    'card_type': None,
                                    'last4': None,
                                    'email_subject': subject,
                                    'email_from': from_addr,
                                    'error': 'Credit card info not found in email'
                                }
                        
                    except Exception:
                        continue
                
            except Exception:
                continue
        
        mail.close()
        mail.logout()
        
        if verbose:
            print(f"❌ Order {order_number} not found in emails")
        
        return {'found': False, 'error': 'Order confirmation email not found'}
        
    except Exception as e:
        if verbose:
            print(f"❌ Error: {str(e)}")
        return {'found': False, 'error': str(e)}



def get_unmatched_transactions():
    url = 'https://portal.revealmarkets.com/public/api/v1/purchasing/banking-transactions'
    headers = {
                "Authorization": "Token 8915365073157a5e061cc9174ef262419b1220e9",
                "Content-Type": "application/json"
            }
    reveal = [] 
    logger.info(f"Parameters for unmatched transactions: {params}")
    while url:
        response = requests.get(url, params=params, headers=headers)
        kk = response.json().get('results', [])   
        reveal.extend(kk)
        url = response.json().get('next', None)   
        return reveal

def get_purchases(is_email_check: bool = False, unmatched_ids: Optional[List[int]] = None) -> List[Dict]:
    url = 'https://skybox.vividseats.com/services/purchases'
    skybox_headers = {
            'X-Api-Token': '8293a10f-6546-457c-8644-2b58a753617a',
            'X-Account': '5052',
            'X-Application-Token': '2140c962-2c86-4826-899a-20e6ae8fad31',
            'Content-Type': 'application/json'
        }
    
    start_date = '2026-02-02'
    end_date = '2026-02-02'
    start_date = datetime.fromisoformat(start_date)
    end_date = datetime.fromisoformat(end_date)
    formatted_start_date = (
            start_date
            .strftime("%Y-%m-%dT%H:%M:%S.000Z")
        )

    formatted_end_date = (
            end_date
            .replace(hour=23, minute=59, second=59, microsecond=999000)
            .strftime("%Y-%m-%dT%H:%M:%S.999Z")
        )

    params = {
                'paymentStatus': 'UNPAID',
                'createdDateFrom': formatted_start_date,
                'createdDateTo': formatted_end_date,
                'minOutstandingBalance': 0.01,
                'paymentMethod': 'CREDITCARD'
            }
    if is_email_check:
        params = [
            ('paymentStatus', 'UNPAID'),
            ('minOutstandingBalance', 0.01),
        ]
        # Add unmatched purchase IDs if provided
        if unmatched_ids:
            for purchase_id in sorted(unmatched_ids):
                params.append(('id', purchase_id))
        else:
            # Default test IDs for manual testing
            params.extend([
                ('id', 352463950),
                ('id', 352462772)
            ])
    logger.info(f"Params for get_purchases: {params}")

    response = requests.get(url, headers=skybox_headers, params=params, timeout=30)
    data = response.json()
    purchases = data.get('rows', [])
    return purchases

def get_purchase_details(purchase_id: int) -> Optional[Dict]:
    """Fetch detailed purchase information including line items from Skybox API."""
    url = f'https://skybox.vividseats.com/services/purchases/{purchase_id}'
    skybox_headers = {
        'X-Api-Token': '8293a10f-6546-457c-8644-2b58a753617a',
        'X-Account': '5052',
        'X-Application-Token': '2140c962-2c86-4826-899a-20e6ae8fad31',
        'Content-Type': 'application/json'
    }
    
    try:
        response = requests.get(url, headers=skybox_headers, timeout=30)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        logger.error(f"Error fetching purchase {purchase_id}: {e}")
        return None

def extract_email_and_cc_from_purchase(purchase_id: int, purchase_details: Dict) -> Dict[str, Optional[str]]:
    """Extract email address and CC number from purchase internalNotes, inventory notes, or email."""
    
    result = {
        'purchase_id': purchase_id,
        'email': None,
        'cc_number': None,
        'order_number': None,
        'cc_source': None  # Track where CC was found: 'notes', 'email', or None
    }
    
    if not purchase_details:
        return result
    
    # Get externalRef (order number) and created date
    result['order_number'] = purchase_details.get('externalRef')
    created_date = purchase_details.get('createdDate')
    
    # Combine all text fields to search
    text_to_search = []
    
    # Add internalNotes
    if purchase_details.get('internalNotes'):
        text_to_search.append(purchase_details.get('internalNotes'))
    
    # Add inventory notes from all lines
    lines = purchase_details.get('lines', [])
    for line in lines:
        inventory = line.get('inventory', {})
        if inventory and inventory.get('notes'):
            text_to_search.append(inventory.get('notes'))
    
    # Join all text
    combined_text = '\n'.join(text_to_search)
    
    # Extract email using regex
    # Pattern matches common email formats
    email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
    email_matches = re.findall(email_pattern, combined_text)
    if email_matches:
        result['email'] = email_matches[0]  # Take first email found
    
    # Extract CC number using regex from notes
    # Patterns: "CC# 7282", "cc# 4846", "CC#7282", etc.
    cc_pattern = r'[Cc][Cc]\s*#\s*(\d+)'
    cc_matches = re.findall(cc_pattern, combined_text)
    if cc_matches:
        result['cc_number'] = cc_matches[0]  # Take first CC number found
        result['cc_source'] = 'notes'
        logger.info(f"  → CC found in notes: {result['cc_number']}")
    
    # FALLBACK: If CC not found in notes and we have email + order number + date, search emails
    if not result['cc_number'] and result['email'] and result['order_number'] and created_date:
        logger.info(f"  → CC not in notes. Searching email for order {result['order_number']}...")
        
        try:
            email_result = get_credit_card_from_email(
                order_number=result['order_number'],
                email_address=result['email'],
                created_date=created_date,
                verbose=False,
                search_all_folders=False
            )
            
            if email_result.get('found'):
                # Combine card type and last4 into cc_number field
                card_type = email_result.get('card_type', 'Unknown')
                last4 = email_result.get('last4', '')
                result['cc_number'] = f"{card_type} {last4}"
                result['cc_source'] = 'email'
                logger.info(f"  ✓ CC found in email: {result['cc_number']}")
            else:
                error_msg = email_result.get('error', 'Unknown error')
                logger.warning(f"  ✗ CC not found in email: {error_msg}")
        except Exception as e:
            logger.error(f"  ✗ Error searching email for CC: {e}")
    
    return result

def update_purchase_internal_notes(purchase_id: int, internal_notes: str) -> bool:
    """Update the internalNotes field for a Skybox purchase."""
    url = f'https://skybox.vividseats.com/services/purchases/{purchase_id}'
    skybox_headers = {
        'X-Api-Token': '8293a10f-6546-457c-8644-2b58a753617a',
        'X-Account': '5052',
        'X-Application-Token': '2140c962-2c86-4826-899a-20e6ae8fad31',
        'Content-Type': 'application/json'
    }
    
    # Minimal payload - only update internalNotes
    payload = {
        "internalNotes": internal_notes
    }
    
    try:
        # response = requests.put(url, headers=skybox_headers, json=payload, timeout=30)
        # response.raise_for_status()
        logger.info(f"  ✓ Successfully updated internalNotes for purchase {purchase_id}")
        return True
    except requests.RequestException as e:
        logger.error(f"  ✗ Error updating purchase {purchase_id}: {e}")
        if hasattr(e.response, 'text'):
            logger.error(f"     Response: {e.response.text}")
        return False

def mark_purchase_as_paid(purchase_id: int) -> bool:
    """Mark Skybox purchase as PAID with outstandingBalance = 0."""
    url = f'https://skybox.vividseats.com/services/purchases/{purchase_id}'
    skybox_headers = {
        'X-Api-Token': '8293a10f-6546-457c-8644-2b58a753617a',
        'X-Account': '5052',
        'X-Application-Token': '2140c962-2c86-4826-899a-20e6ae8fad31',
        'Content-Type': 'application/json'
    }
    
    # Payload to mark purchase as paid
    payload = {
        "outstandingBalance": 0,
        "paymentStatus": "PAID"
    }
    
    try:
        # response = requests.put(url, headers=skybox_headers, json=payload, timeout=30)
        # response.raise_for_status()
        logger.info(f"  ✓ Successfully marked purchase {purchase_id} as PAID")
        return True
    except requests.RequestException as e:
        logger.error(f"  ✗ Error updating purchase {purchase_id}: {e}")
        if hasattr(e.response, 'text'):
            logger.error(f"     Response: {e.response.text}")
        return False

def update_matched_purchases_to_paid(matched_purchase_ids: List[int]) -> Dict[str, int]:
    """Update all matched purchases to PAID status with zero balance."""
    logger.info("\n" + "="*80)
    logger.info("MARKING MATCHED PURCHASES AS PAID")
    logger.info("="*80)
    logger.info(f"\nProcessing {len(matched_purchase_ids)} matched purchases...\n")
    
    success_count = 0
    failed_count = 0
    
    for purchase_id in matched_purchase_ids:
        logger.info(f"Purchase ID: {purchase_id}")
        success = ""
        # success = mark_purchase_as_paid(purchase_id)
        
        if success:
            success_count += 1
        else:
            failed_count += 1
        
        logger.info(f"  {'-'*76}")
    
    logger.info(f"\n{'='*80}")
    logger.info("SUMMARY:")
    logger.info(f"  Total matched purchases: {len(matched_purchase_ids)}")
    logger.info(f"  Successfully updated to PAID: {success_count}")
    logger.info(f"  Failed updates: {failed_count}")
    logger.info(f"{'='*80}\n")
    
    return {
        'total': len(matched_purchase_ids),
        'success': success_count,
        'failed': failed_count
    }

def print_purchase_internal_notes(skybox_purchases: List[Dict], purchase_detail_mapping: Dict[int, Dict]) -> None:
    """
    Print internalNotes for all purchases. If null, show what the formatted notes would be.
    
    Args:
        skybox_purchases: List of Skybox purchase summaries
        purchase_detail_mapping: Dictionary mapping purchase_id to detailed purchase info
    """
    logger.info("\n" + "="*80)
    logger.info("INTERNAL NOTES FOR ALL PURCHASES")
    logger.info("="*80 + "\n")
    
    null_count = 0
    populated_count = 0
    
    for purchase in skybox_purchases:
        purchase_id = purchase.get('id')
        current_internal_notes = purchase.get('internalNotes')
        
        logger.info(f"Purchase ID: {purchase_id}")
        
        # Check if internalNotes is null or empty
        if current_internal_notes is None or current_internal_notes == '':
            null_count += 1
            logger.info(f"  Current internalNotes: [NULL]")
            
            # Get the formatted notes that would be used
            purchase_details = purchase_detail_mapping.get(purchase_id)
            if purchase_details:
                extracted_info = extract_email_and_cc_from_purchase(purchase_id, purchase_details)
                
                # Format the notes
                formatted_notes = ""
                if extracted_info.get('order_number'):
                    formatted_notes += extracted_info['order_number']
                
                if extracted_info.get('email'):
                    if formatted_notes:
                        formatted_notes += " / "
                    formatted_notes += extracted_info['email']
                
                if extracted_info.get('cc_number'):
                    formatted_notes += f"  CC# {extracted_info['cc_number']}  "
                
                if formatted_notes.strip():
                    logger.info(f"  Formatted (would be): \"{formatted_notes}\"")
                    
                    # Print the raw notes from inventory for reference
                    lines = purchase_details.get('lines', [])
                    for line in lines:
                        inventory = line.get('inventory', {})
                        if inventory and inventory.get('notes'):
                            logger.info(f"  Raw inventory notes: \"{inventory.get('notes')}\"")
                            break  # Only show first line's notes
                else:
                    logger.info(f"  Formatted (would be): [NO DATA AVAILABLE]")
            else:
                logger.info(f"  Formatted (would be): [PURCHASE DETAILS NOT FOUND]")
        else:
            populated_count += 1
            logger.info(f"  Current internalNotes: \"{current_internal_notes}\"")
        
        logger.info(f"  {'-'*76}")
    
    logger.info(f"\n{'='*80}")
    logger.info("SUMMARY:")
    logger.info(f"  Total purchases: {len(skybox_purchases)}")
    logger.info(f"  With internalNotes: {populated_count}")
    logger.info(f"  NULL internalNotes: {null_count}")
    logger.info(f"{'='*80}\n")

def match_purchases_by_description(skybox_purchases) -> List[Dict]:
    """
    Match Skybox purchases with Reveal Market transactions by description.
    Skybox: exact date | Reveal Market: date + 3 days for processing delay.
    """
    all_matches = []
    
    # Fetch Skybox purchases (fewer items, so iterate through these)
    # skybox_purchases = get_purchases(is_email_check=False)
    logger.info(f"Found {len(skybox_purchases)} Skybox purchases to process")
    
    # Fetch all Reveal Market transactions (more items, so search through these)
    reveal_transactions = get_unmatched_transactions()
    logger.info(f"Found {len(reveal_transactions)} Reveal Market transactions to search\n")
    count = 1 
    purchase_detail_mapping = {}
    # Process each Skybox purchase
    for purchase in skybox_purchases:
        purchase_id = purchase.get('id')
        count += 1
        # Get detailed purchase info with line items
        purchase_details = get_purchase_details(purchase_id)
        purchase_detail_mapping[purchase_id] = purchase_details
        if not purchase_details:
            continue
        
        # Check each line item's description
        lines = purchase_details.get('lines', [])
        for line in lines:
            line_id = line.get('id')
            line_description = line.get('description', '')
            
            if not line_description:
                continue
            
            # Track if this line found a match
            found_match = False
            
            # STRATEGY 1: Search through all Reveal transactions for matching range_match descriptions
            for reveal_transaction in reveal_transactions:
                if found_match:
                    break
                    
                range_matches = reveal_transaction.get('range_matches', [])
                
                # Skip if no range_matches
                if not range_matches:
                    continue
                
                # Check each range_match
                for range_match in range_matches:
                    range_description = range_match.get('description', '')
                    
                    # Skip if range_match description is empty
                    if not range_description:
                        continue
                    
                    # Check if descriptions match
                    if range_description.strip() == line_description.strip():
                        all_matches.append({
                            'skybox_purchase_id': purchase_id,
                            'skybox_purchase': purchase_details,
                            'matched_line': line,
                            'reveal_transaction_id': reveal_transaction.get('id'),
                            'reveal_amount': reveal_transaction.get('amount'),
                            'reveal_date': reveal_transaction.get('date'),
                            'reveal_description': reveal_transaction.get('description'),
                            'range_match': range_match,
                            'match_type': 'range_match_description',
                            'match_strategy': 'primary'
                        })
                        found_match = True
                        break
            
            # STRATEGY 2: If no match in range_matches, check matching_group.purchase_activity
            if not found_match:
                for reveal_transaction in reveal_transactions:
                    matching_group = reveal_transaction.get('matching_group', {})
                    if not matching_group:
                        continue
                    
                    purchase_activities = matching_group.get('purchase_activity', [])
                    if not purchase_activities:
                        continue
                    
                    # Check each purchase activity line item
                    for activity in purchase_activities:
                        activity_line_description = activity.get('line_item_description', '')
                        
                        if not activity_line_description:
                            continue
                        
                        # Check if descriptions match
                        if activity_line_description.strip() == line_description.strip():
                            all_matches.append({
                                'skybox_purchase_id': purchase_id,
                                'skybox_purchase': purchase_details,
                                'matched_line': line,
                                'reveal_transaction_id': reveal_transaction.get('id'),
                                'reveal_amount': reveal_transaction.get('amount'),
                                'reveal_date': reveal_transaction.get('date'),
                                'reveal_description': reveal_transaction.get('description'),
                                'purchase_activity': activity,
                                'match_type': 'purchase_activity_description',
                                'match_strategy': 'fallback'
                            })
                            found_match = True
                            break
                    
                    if found_match:
                        break
    
    logger.info(f"Purchase Count: {count}")
    
    # Count matches by strategy
    primary_matches = sum(1 for m in all_matches if m.get('match_strategy') == 'primary')
    fallback_matches = sum(1 for m in all_matches if m.get('match_strategy') == 'fallback')
    
    logger.info(f"\nTotal matches found: {len(all_matches)}")
    logger.info(f"  - Primary strategy (range_matches): {primary_matches}")
    logger.info(f"  - Fallback strategy (purchase_activity): {fallback_matches}")
    
    return all_matches , purchase_detail_mapping

def get_matched_purchase_ids() -> List[int]:
    """Get unique Skybox purchase IDs with matching range_match descriptions."""
    matches = match_purchases_by_description()
    
    # Extract unique purchase IDs
    matched_purchase_ids = list(set([match['skybox_purchase_id'] for match in matches]))
    matched_purchase_ids.sort()
    
    logger.info(f"\nUnique Skybox Purchase IDs with matches: {len(matched_purchase_ids)}")
    logger.info(f"Purchase IDs: {matched_purchase_ids}")
    
    return matched_purchase_ids

def get_unmatched_purchase_ids() -> List[int]:
    """Get Skybox purchase IDs with no matching Reveal transaction descriptions."""
    # Fetch all Skybox purchases
    skybox_purchases = get_purchases(is_email_check=False)
    all_purchase_ids = {purchase.get('id') for purchase in skybox_purchases}
    logger.info(f"Total Skybox purchases: {len(all_purchase_ids)}")
    
    # Get matched purchase IDs
    matches = match_purchases_by_description()
    matched_purchase_ids = {match['skybox_purchase_id'] for match in matches}
    logger.info(f"Matched purchases: {len(matched_purchase_ids)}")
    
    # Find unmatched purchase IDs
    unmatched_purchase_ids = list(all_purchase_ids - matched_purchase_ids)
    unmatched_purchase_ids.sort()
    
    logger.info(f"\nUnmatched Skybox Purchase IDs: {len(unmatched_purchase_ids)}")
    logger.info(f"Unmatched Purchase IDs: {unmatched_purchase_ids}")
    
    return unmatched_purchase_ids

def get_matched_and_unmatched_purchase_ids(skybox_purchases) -> Dict[str, List[int]]:
    """Get matched and unmatched Skybox purchase IDs in one call (more efficient)."""
    # Fetch all Skybox purchases
    # skybox_purchases = get_purchases(is_email_check=False)
    all_purchase_ids = {purchase.get('id') for purchase in skybox_purchases}
    logger.info(f"Total Skybox purchases: {len(all_purchase_ids)}")
    
    # Get matches (only called once)
    matches, purchase_detail_mapping = match_purchases_by_description(skybox_purchases)
    
    # Extract matched purchase IDs
    matched_purchase_ids = list({match['skybox_purchase_id'] for match in matches})
    matched_purchase_ids.sort()
    
    # Find unmatched purchase IDs
    unmatched_purchase_ids = list(all_purchase_ids - set(matched_purchase_ids))
    unmatched_purchase_ids.sort()
    
    # Print summary
    logger.info(f"\nUnique Skybox Purchase IDs with matches: {len(matched_purchase_ids)}")
    logger.info(f"Matched Purchase IDs: {matched_purchase_ids}")
    
    logger.info(f"\nUnmatched Skybox Purchase IDs: {len(unmatched_purchase_ids)}")
    logger.info(f"Unmatched Purchase IDs: {unmatched_purchase_ids}")
    
    # Filter unmatched purchases by payment method ACH
    ach_unmatched = []
    logger.info(f"\n{'='*80}")
    logger.info("UNMATCHED PURCHASES WITH PAYMENT METHOD: ACH")
    logger.info(f"{'='*80}")
    

    logger.info(f"{'='*80}")
    
    return purchase_detail_mapping,{
        'matched': matched_purchase_ids,
        'unmatched': unmatched_purchase_ids,
        'ach_unmatched': [item['id'] for item in ach_unmatched],
        'ach_unmatched_details': ach_unmatched,
        'total_purchases': len(all_purchase_ids),
        'total_matches': len(matches)
    }

# Run the combined function
skybox_purchases = get_purchases(is_email_check=False)

logger.info("="*80)
logger.info("GETTING MATCHED AND UNMATCHED PURCHASE IDs")
logger.info("="*80)
purchase_detail_mapping, result = get_matched_and_unmatched_purchase_ids(skybox_purchases)

# Example: Extract email and CC info from a specific purchase
logger.info("\n" + "="*80)
logger.info("PROCESSING PURCHASES WITH NULL INTERNAL NOTES")
logger.info("="*80)

# Filter purchases where internalNotes is null
null_notes_purchases = [p for p in skybox_purchases if p.get('internalNotes') is None or p.get('internalNotes') == '']
logger.info(f"\nFound {len(null_notes_purchases)} purchases with null/empty internalNotes")
logger.info(f"Total purchases: {len(skybox_purchases)}\n")

update_count = 0
skip_count = 0

# for purchase in null_notes_purchases:
#     purchase_id = purchase.get('id')
    
#     # Extract email and CC info
#     res = extract_email_and_cc_from_purchase(purchase_id, purchase_detail_mapping.get(purchase_id))
    
#     # Format the internalNotes string
#     # Format: "order_number / email  CC# cc_number  "
#     formatted_notes = ""
    
#     if res.get('order_number'):
#         formatted_notes += res['order_number']
    
#     if res.get('email'):
#         if formatted_notes:
#             formatted_notes += " / "
#         formatted_notes += res['email']
    
#     if res.get('cc_number'):
#         formatted_notes += f"  CC# {res['cc_number']}  "
    
#     # Print results
#     logger.info(f"Purchase ID: {purchase_id}")
#     logger.info(f"  Extracted Info: {res}")
#     logger.info(f"  Formatted internalNotes: \"{formatted_notes}\"")
    
#     # Update the purchase if we have any formatted notes
#     if formatted_notes.strip():
#         success = ""
#         # success = update_purchase_internal_notes(purchase_id, formatted_notes)
#         if success:
#             update_count += 1
#         else:
#             skip_count += 1
#     else:
#         logger.info("  ⚠ No data found to update - skipping")
#         skip_count += 1
    
#     logger.info(f"  {'-'*76}")

# logger.info(f"\n{'='*80}")
# logger.info("SUMMARY:")
# logger.info(f"  Total purchases with null internalNotes: {len(null_notes_purchases)}")
# logger.info(f"  Successfully updated: {update_count}")
# logger.info(f"  Skipped: {skip_count}")
# logger.info(f"{'='*80}")

# ============================================================================
# PRINT ALL INTERNAL NOTES
# ============================================================================

# Print internalNotes for all purchases (current and what would be formatted)
print_purchase_internal_notes(skybox_purchases, purchase_detail_mapping)

# ============================================================================
# MARK MATCHED PURCHASES AS PAID
# ============================================================================

# Update all matched purchases to PAID status
if result.get('matched'):
    # paid_result = update_matched_purchases_to_paid(result['matched'])
    pass
else:
    logger.info("\n✗ No matched purchases to update")

# ============================================================================
# FAST EMAIL SEARCH - Uses server-side IMAP search (INSTANT results!)
# ============================================================================

# Search for order number across all folders

# # Display results
# if emails:
#     print(f"\n{'='*80}")
#     print(f" FOUND {len(emails)} EMAIL(S):")
#     print(f"{'='*80}")
    
#     for i, email_data in enumerate(emails, 1):
#         print(f"\n{i}. Subject: {email_data['subject']}")
#         print(f"   From: {email_data['sender']}")
#         print(f"   Date: {email_data['date_str']}")
#         print(f"   Folder: {email_data['folder']}")
#         print(f"   Body preview:\n   {email_data['body'][:400]}...")
#         print(f"\n   {'─'*76}")
# else:
#     print("\n✗ No emails found with '130696091'")




# ---------------------------------EMAIL FAST------------------------
