"""Generate reports solely from persisted, approved advisory context."""
import re
import unicodedata
from report_repository import get_report, save_report
from report_generator import generate_english_report, validate_latin_script
from report_schema import AgriculturalReport
from weather_certainty import validate_report_forecasts
from report_context import SourceReference, WeatherSnapshot
from weather_advisory import get_advisory_context
from safety_validator import validate_agricultural_answer, UnsafeAgriculturalAnswer


def validate_report_content(report):
    report = AgriculturalReport.model_validate(report)
    data = report.model_dump()

    validate_report_forecasts(data)
    if not validate_latin_script(data):
        raise ValueError('Non-Latin report')
    chemical_context_re = re.compile(
        r'\b(?:spray|solution|concentration|dilut(?:e|ion)|mix|neem|pesticide|fungicide|insecticide|herbicide|fertilizer|urea|dap|mop)\b'
    )
    for field_name, value in data.items():
        for text in value if isinstance(value, list) else [value]:
            if text is None:
                continue
            if any(unicodedata.category(c) in ('Cf','Cc') and c not in '\n\t\r' for c in text):
                raise ValueError('Invalid report characters')
            # Preserve the existing chemical safety gate for generated report prose.
            if field_name == 'problem_description':
                normalized = unicodedata.normalize('NFKC', text).casefold()
                if not chemical_context_re.search(normalized):
                    # Allow observational symptom-extent percentages (e.g. "50% of leaves") in problem_description only.
                    scrubbed = re.sub(r'\d+(?:[.,]\d+)?\s*(?:%|percent\b)', 'some', normalized)
                    validate_agricultural_answer({'advice': scrubbed, 'follow_up_question': 'Check field conditions.'})
                    continue
            validate_agricultural_answer({'advice':text, 'follow_up_question':'Check field conditions.'})
            # Explicit numeric quantities/concentrations in English report prose are blocked,
            # including a direct regression guard independent of the upstream model.
            normalized = unicodedata.normalize('NFKC', text).casefold()
            if re.search(r'\d+(?:[.,/⁄]\d+)?\s*(?:%|(?:mg|kg|g|ml|l|ppm|ppb|grams?|kilograms?|milligrams?|lit(?:er|re)s?|millilit(?:er|re)s?|percent)\b)', normalized):
                raise ValueError('Unverified quantitative treatment')
    return data


def prepare_report(owner, message_id, *, db_path=None):
    saved = get_report(owner, message_id, db_path=db_path)
    if saved is not None:
        return {'status':'ready','message_id':message_id,'report_language':'en',
                'reused':True,'pdf_path':f'/reports/{message_id}/pdf'}
    context = get_advisory_context(owner, message_id, db_path=db_path)
    if context is None:
        return {'status':'not_found'}
    try:
        sources = [SourceReference.model_validate({k:s.get(k) for k in
                    ('source_name','source_url','review_status','last_verified')}).model_dump(mode='json')
                   for s in context['sources'] or []]
        weather = context['weather']
        if weather is not None:
            weather = WeatherSnapshot.model_validate(weather).model_dump(mode='json')
        output = generate_english_report(context['question'],context['advice'],context['language'],context['follow_up_question'])
        if output.get('status') != 'success':
            return {'status':'report_unavailable'}
        report = validate_report_content(output['report'])
        # Repository rechecks ownership and assistant role at insert time.
        created = save_report(owner,message_id,report,context['language'],weather=weather,sources=sources,db_path=db_path)
    except (ValueError, TypeError, KeyError, UnsafeAgriculturalAnswer):
        return {'status':'report_unavailable'}
    if get_report(owner,message_id,db_path=db_path) is None:
        return {'status':'not_found'}
    return {'status':'ready','message_id':message_id,'report_language':'en',
            'reused':not created,'pdf_path':f'/reports/{message_id}/pdf'}
