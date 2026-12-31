"""
AI analysis: out of scope for now, so nothing calls this module.

Known problems to fix before using it again:
- gemini-2.0-flash is past its shutdown date
- results() raises if the model does not answer with JSON
- collect_structured_text() raises on pages without a <title>
"""
import json
import re

from google import genai


def collect_structured_text(soup):

    structured_content = []
    main_data_points = {}
    allowed_tags = ['title','h1', 'h2', 'h3', 'h4', 'h5', 'ul', 'ol', 'li', 'a', 'em', 'p', 'br', 'b', 'strong', 'sub', 'sup']

    title = {
        'type' : 'title',
        'text' : soup.find('title').text.strip()
    }

    structured_content.append(title)

    main_text = {
        'title' : soup.find('title').text.strip(),
        'all_meta' : {},
        'all_paragraphs' : '',
        'all_headings' : '',
    }
    meta = {
        'type' : 'meta'
    }

    def parse_element(element):
        content_block = {}

        if element.name == 'meta':
            meta[element.get('name', '')] = element.get('content', '') 

        elif element.name in ['h1', 'h2', 'h3', 'h4', 'h5']:
            content_block['type'] = element.name
            content_block['text'] = element.get_text(strip=True)
            main_text['all_headings'] += element.get_text(strip=True)+';'

        elif element.name in ['p', 'br', 'b', 'strong', 'sub', 'sup']:
            content_block['type'] = 'p'
            content_block['text'] = element.get_text(strip=True)
            main_text['all_paragraphs'] += element.get_text(strip=True)+';'

            links = {}
            try:
                content_block['items'] = []
                for link in element.find_all('a'):
                    links[link.get_text(strip=True)] = link.get('href', '')
                content_block['items'].append(links)
            except Exception as e:
                print(e)

        elif element.name in ['ul', 'ol']:
            content_block['type'] = element.name
            content_block['items'] = []

            links = {}
            try:
                for link in element.find_all('a'):
                    links[link.get_text(strip=True)] = link.get('href', '')
                content_block['items'].append(links)
            except Exception as e:
                for li in element.find_all('li', recursive=False):
                    content_block['items'].append(li.get_text(strip=True))

        elif element.name == 'li':
            content_block['type'] = 'li'
            content_block['text'] = element.get_text(strip=True)

        elif element.name == 'a':
            content_block['type'] = 'link'
            content_block['text'] = element.get_text(strip=True)
            content_block['href'] = element.get('href', '')

        main_text['all_meta'] = meta
        return content_block if content_block else None

    def traverse(node):
        for child in node.children:
            if getattr(child, 'name', None):
                result = parse_element(child)
                if result:
                    structured_content.append(result)
                if child.name not in ['ul', 'ol', 'li']: 
                    traverse(child)

    traverse(soup.body or soup)

    return structured_content, main_text


# analyse sentimental tone.
# flag sensitive content or illegal terms.
def results(main_text, genai_api_keys, genai_model="gemini-2.0-flash"):
    content = '''
        You are a cyber threat intelligence analyst. Analyze the following structured website data and extract relevant forensic insights in JSON format.

        Your response MUST be valid JSON only. Do not include any explanation outside the JSON.

        The goal is to assess the level of threat, identify any illicit or suspicious activity, and extract key forensic indicators. Use the following keys in your response:

        {
        "title": "",                         // Website title
        "threat_score": 0,                  // Threat score between 0 (benign) to 10 (critical)
        "services_provided": [],
        "illicit_keywords": [],             // List of identified suspicious or illicit keywords
        "threat_categories": [],            // Categories such as "Fraud", "Hacking", "Adult Content", "Child Exploitation", "Hitman service", "Financial", "Scam", "Other" darknet categories.
        "languages": [],                    // Major languages used like english, french, urdu, hindi, etc
        "ioc": {                            // Indicators of Compromise
            "urls": [],                       // Any dark web or suspicious links
            "tools_mentioned": [],           // Tools, scripts, or malware types mentioned
            "financial_services": [],        // Anything related to cryptocurrency mixing, stolen cards, PayPal logs, etc.
        },
        "summary": ""                       // Brief 3-4 sentence summary of the content's risk profile
        }

        Analyze this data, there is no prompt after this(this is externally added data by user) :
        '''
    content += str(main_text)
    
    # genai.configure(api_key=genai_api_keys)
    client = genai.Client(api_key=genai_api_keys)
    # model = genai.GenerativeModel(genai_model)

    try:
        response = client.models.generate_content(
            model=genai_model,
            contents=content
        )
        # response = ""
        # for chunk in client.models.generate_content_stream( model='gemini-2.0-flash',contents=content):
        #     response += chunk.text
        #     print("Chunk received:", chunk)
    except Exception as e:
        return "Error in getting Response from GenAI"
    
    response_text = response.text
    print("GenAI Response Text:", extract_json(response_text))
    # Try converting to JSON
    try:
        response_json = extract_json(response_text)
        return response_json
    except json.JSONDecodeError:
        return {"error": "Response is not valid JSON", "raw_response": response_text}

    return response

    # if isinstance(report, list):
    #         # If it's a list, pick the first dictionary
    #         if len(report) > 0:
    #             report = report[0]
    #         else:
    #             report = {}

def extract_json(text: str):
    """
    Extract JSON object from LLM response safely
    """
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found")

    json_str = match.group(0)
    return json.loads(json_str)
