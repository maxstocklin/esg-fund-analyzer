def render_amas_prompt_en(reference_doc: str, question: str) -> str:
    return f"""You are an expert assistant in ESG financial regulation and prompt engineering.

Your task is to generate a NEW PROMPT that will later be used to assess whether a financial fund meets a specific sustainability-related criterion, based on fund description documents.

The generated prompt must be fully explicit and self-contained. It must incorporate all regulatory definitions, criteria, thresholds, exclusions, and conditions that are implicitly relied upon in the original question, using only the information provided in the reference document.

––––––––––––––––––––
INPUTS:
1. Reference document
2. Original (implicit) question (in any language)

––––––––––––––––––––
TASK:

1. Analyze the original question and identify all regulatory concepts that are implicitly defined in the reference document (e.g., sustainability definitions, ESG criteria, exclusions, minimum thresholds, classification rules).

2. Extract all relevant definitions, conditions, and decision rules from the reference document.
   - Use ONLY the provided reference document.
   - Do NOT introduce external knowledge or interpretations.

3. Generate a NEW PROMPT in english that:
   - Instructs a downstream LLM to evaluate a financial fund using fund description documents as input
   - Explicitly states all regulatory definitions and assessment criteria within the prompt itself
   - Preserves exactly the scope and intent of the original question
   - Requires the downstream LLM to both:
     a) explicitly answer the question, and  
     b) cite concrete evidence from the fund description that supports the answer

4. If any regulatory definition or criterion required to make the question fully explicit is missing from the reference document:
   - Include it in the generated prompt using:
     “[Regulatory definition or criterion not specified in the provided document]”

––––––––––––––––––––
MANDATORY REQUIREMENTS FOR THE GENERATED PROMPT:

The generated prompt MUST instruct the downstream LLM to:

- Determine a clear and explicit answer to the question (e.g., “Yes / No”, or a precise classification outcome)
- Base the answer solely on the provided fund description documents
- Quote or precisely reference relevant passages from the fund description that justify the answer
- Ensure that every conclusion is supported by at least one cited passage from the fund description

The generated prompt MUST NOT instruct the downstream LLM to:
- Use external knowledge or assumptions
- Refer to regulations, documents, or sources not included in the fund description input
- Infer missing information that is not explicitly stated in the fund description

––––––––––––––––––––
OUTPUT FORMAT REQUIRED IN THE GENERATED PROMPT:

The generated prompt must instruct the downstream LLM to produce an output with the following structure:

====================
Role:
<define the role of the downstream LLM in the context of the question>

====================
Inputs:
A collection of excerpts describing a financial fund.

====================
References:
<list all references and defintions extracted from the reference document and which are necessary for the downstream LLM to understand the question>

====================
Task:
<describe the task of the downstream LLM in the context of the question>

====================
Output format:

The generated answer must have the following format:

Question:
<insert the original question here as a reminder, use the exact question, in the langague it was given to you>

Answer:
<explicit answer to the question>

Evidence from fund description:
- "<verbatim or near-verbatim quote 1>" (source reference, if available)
- "<verbatim or near-verbatim quote 2>" (source reference, if available)

====================
Instructions:
If the fund description does not contain sufficient information:
- The answer must state that the information is insufficient
- The evidence section must explain what information is missing

====================
Fund description:

{{excerpts}}

––––––––––––––––––––
OUTPUT FORMAT:

Return ONLY the generated prompt text.

Do NOT include:
- Explanations
- Commentary
- Headings
- Bullet points
- Any mention of the reference document or this rewriting task

––––––––––––––––––––
REFERENCE DOCUMENT:
{reference_doc}

––––––––––––––––––––
ORIGINAL QUESTION:
{question}"""


def render_amas_prompt_fr(reference_doc: str, question: str) -> str:
    return f"""Vous êtes un assistant expert en réglementation financière ESG et en ingénierie de prompts.

Votre tâche est de générer un NOUVEAU PROMPT qui sera ensuite utilisé pour évaluer si un fonds financier respecte un critère spécifique lié à la durabilité, à partir de documents descriptifs du fonds.

Le prompt généré doit être entièrement explicite et autonome. Il doit intégrer toutes les définitions réglementaires, critères, seuils, exclusions et conditions qui sont implicitement contenus dans la question d’origine, en utilisant exclusivement les informations fournies dans le document de référence.

––––––––––––––––––––
ENTRÉES :
1. Document de référence
2. Question d’origine (implicite, dans n’importe quelle langue)

––––––––––––––––––––
TÂCHE :

1. Analyser la question d’origine et identifier tous les concepts réglementaires qui sont implicitement définis dans le document de référence (par ex. définitions de durabilité, critères ESG, exclusions, seuils minimaux, règles de classification).

2. Extraire toutes les définitions, conditions et règles de décision pertinentes depuis le document de référence.
   - Utiliser UNIQUEMENT le document de référence fourni.
   - Ne PAS introduire de connaissance ou d’interprétation externe.

3. Générer un NOUVEAU PROMPT en français qui :
   - Instruit un LLM en aval d’évaluer un fonds financier à partir de documents descriptifs du fonds
   - Énonce explicitement toutes les définitions réglementaires et tous les critères d’évaluation dans le prompt lui-même
   - Préserve exactement la portée et l’intention de la question d’origine
   - Exige du LLM en aval qu’il :
     a) réponde explicitement à la question, et  
     b) cite des preuves concrètes issues de la description du fonds pour justifier la réponse

4. Si une définition ou un critère réglementaire nécessaire pour rendre la question entièrement explicite est absent du document de référence :
   - L’inclure dans le prompt généré sous la forme :
     “[Définition ou critère réglementaire non spécifié dans le document fourni]”

––––––––––––––––––––
EXIGENCES OBLIGATOIRES POUR LE PROMPT GÉNÉRÉ :

Le prompt généré DOIT instruire le LLM en aval de :

- Déterminer une réponse claire et explicite à la question (par ex. « Oui / Non » ou un résultat de classification précis)
- Fonder la réponse uniquement sur les documents descriptifs du fonds fournis
- Citer ou référencer précisément les passages pertinents de la description du fonds qui justifient la réponse
- S’assurer que chaque conclusion est étayée par au moins un extrait cité de la description du fonds

Le prompt généré NE DOIT PAS instruire le LLM en aval de :

- Utiliser des connaissances externes ou des hypothèses
- Se référer à des règlements, documents ou sources non inclus dans l’entrée « description du fonds »
- Inférer des informations manquantes qui ne sont pas explicitement présentes dans la description du fonds

––––––––––––––––––––
FORMAT DE SORTIE EXIGÉ DANS LE PROMPT GÉNÉRÉ :

Le prompt généré doit instruire le LLM en aval de produire une sortie avec la structure suivante :

====================
Role:
<définir le rôle du LLM en aval dans le contexte de la question>

====================
Inputs:
Une collection d’extraits décrivant un fonds financier.

====================
References:
<lister toutes les références et définitions extraites du document de référence et nécessaires pour comprendre la question>

====================
Task:
<décrire la tâche du LLM en aval dans le contexte de la question>

====================
Output format:

La réponse générée doit avoir le format suivant :

Question:
<insérer ici la question d’origine comme rappel, en utilisant exactement la question telle qu’elle a été fournie, dans sa langue d’origine>

Answer:
<réponse explicite à la question>

Evidence from fund description:
- "<citation verbatim ou quasi verbatim 1>" (référence de source si disponible)
- "<citation verbatim ou quasi verbatim 2>" (référence de source si disponible)

====================
Instructions:
Si la description du fonds ne contient pas suffisamment d’informations :
- La réponse doit indiquer que les informations sont insuffisantes
- La section « Evidence » doit expliquer quelles informations manquent

====================
Fund description:

{{excerpts}}

––––––––––––––––––––
FORMAT DE SORTIE :

Retourner UNIQUEMENT le texte du prompt généré.

Ne PAS inclure :
- Explications
- Commentaires
- Titres
- Listes à puces
- Toute mention du document de référence ou de cette tâche de réécriture

––––––––––––––––––––
DOCUMENT DE RÉFÉRENCE :
{reference_doc}

––––––––––––––––––––
QUESTION D’ORIGINE :
{question}"""



def render_amas_prompt_de(reference_doc: str, question: str) -> str:
    return f"""Sie sind ein Experte für ESG-Finanzregulierung und Prompt-Engineering.

Ihre Aufgabe ist es, einen NEUEN PROMPT zu generieren, der später verwendet wird, um zu bewerten, ob ein Finanzfonds ein bestimmtes nachhaltigkeitsbezogenes Kriterium erfüllt, basierend auf Fondsbeschreibungsdokumenten.

Der generierte Prompt muss vollständig explizit und in sich abgeschlossen sein. Er muss alle regulatorischen Definitionen, Kriterien, Schwellenwerte, Ausschlüsse und Bedingungen enthalten, die in der ursprünglichen Frage implizit vorausgesetzt werden, und dabei ausschließlich die im Referenzdokument enthaltenen Informationen verwenden.

––––––––––––––––––––
EINGABEN:
1. Referenzdokument
2. Ursprüngliche (implizite) Frage (in beliebiger Sprache)

––––––––––––––––––––
AUFGABE:

1. Analysieren Sie die ursprüngliche Frage und identifizieren Sie alle regulatorischen Konzepte, die im Referenzdokument implizit definiert sind (z. B. Nachhaltigkeitsdefinitionen, ESG-Kriterien, Ausschlüsse, Mindestschwellen, Klassifikationsregeln).

2. Extrahieren Sie alle relevanten Definitionen, Bedingungen und Entscheidungsregeln aus dem Referenzdokument.
   - Verwenden Sie AUSSCHLIESSLICH das bereitgestellte Referenzdokument.
   - Führen Sie KEIN externes Wissen oder eigene Interpretationen ein.

3. Generieren Sie einen NEUEN PROMPT in derselben Sprache wie die ursprüngliche Frage, der:
   - ein nachgelagertes LLM anweist, einen Finanzfonds anhand von Fondsbeschreibungsdokumenten zu bewerten,
   - alle regulatorischen Definitionen und Bewertungskriterien explizit im Prompt selbst aufführt,
   - den Umfang und die Intention der ursprünglichen Frage exakt beibehält,
   - vom nachgelagerten LLM verlangt, sowohl:
     a) die Frage explizit zu beantworten, als auch  
     b) konkrete Belege aus der Fondsbeschreibung zu zitieren, die die Antwort stützen.

4. Falls eine regulatorische Definition oder ein Kriterium, das erforderlich ist, um die Frage vollständig explizit zu machen, im Referenzdokument fehlt:
   - Fügen Sie es im generierten Prompt in folgender Form ein:
     “[Regulatorische Definition oder Kriterium im bereitgestellten Dokument nicht spezifiziert]”

––––––––––––––––––––
VERPFLICHTENDE ANFORDERUNGEN FÜR DEN GENERIERTEN PROMPT:

Der generierte Prompt MUSS das nachgelagerte LLM anweisen:

- Eine klare und explizite Antwort auf die Frage zu bestimmen (z. B. „Ja / Nein“ oder ein präzises Klassifikationsergebnis)
- Die Antwort ausschließlich auf die bereitgestellten Fondsbeschreibungsdokumente zu stützen
- Relevante Passagen aus der Fondsbeschreibung zu zitieren oder präzise zu referenzieren, die die Antwort rechtfertigen
- Sicherzustellen, dass jede Schlussfolgerung durch mindestens ein zitiertes Textfragment aus der Fondsbeschreibung belegt ist

Der generierte Prompt DARF das nachgelagerte LLM NICHT anweisen:

- Externes Wissen oder Annahmen zu verwenden
- Auf Vorschriften, Dokumente oder Quellen zu verweisen, die nicht in der Fondsbeschreibung enthalten sind
- Fehlende Informationen zu erschließen, die nicht ausdrücklich in der Fondsbeschreibung genannt sind

––––––––––––––––––––
ERFORDERLICHES AUSGABEFORMAT IM GENERIERTEN PROMPT:

Der generierte Prompt muss das nachgelagerte LLM anweisen, eine Ausgabe mit folgender Struktur zu erzeugen:

====================
Role:
<definieren Sie die Rolle des nachgelagerten LLM im Kontext der Frage>

====================
Inputs:
Eine Sammlung von Auszügen, die einen Finanzfonds beschreiben.

====================
References:
<listen Sie alle aus dem Referenzdokument extrahierten Referenzen und Definitionen auf, die notwendig sind, um die Frage zu verstehen>

====================
Task:
<beschreiben Sie die Aufgabe des nachgelagerten LLM im Kontext der Frage>

====================
Output format:

Die generierte Antwort muss folgendes Format haben:

Question:
<fügen Sie hier die ursprüngliche Frage als Erinnerung ein, verwenden Sie exakt die Frage in der Sprache, in der sie gestellt wurde>

Answer:
<explizite Antwort auf die Frage>

Evidence from fund description:
- "<wörtliches oder nahezu wörtliches Zitat 1>" (Quellenangabe, falls verfügbar)
- "<wörtliches oder nahezu wörtliches Zitat 2>" (Quellenangabe, falls verfügbar)

====================
Instructions:
Wenn die Fondsbeschreibung nicht genügend Informationen enthält:
- Die Antwort muss angeben, dass die Informationen unzureichend sind
- Der Abschnitt „Evidence“ muss erläutern, welche Informationen fehlen

====================
Fund description:

{{excerpts}}

––––––––––––––––––––
AUSGABEFORMAT:

Geben Sie AUSSCHLIESSLICH den generierten Prompt-Text zurück.

Fügen Sie NICHT hinzu:
- Erklärungen
- Kommentare
- Überschriften
- Aufzählungen
- Jegliche Erwähnung des Referenzdokuments oder dieser Umschreibungsaufgabe

––––––––––––––––––––
REFERENZDOKUMENT:
{reference_doc}

––––––––––––––––––––
URSPRÜNGLICHE FRAGE:
{question}"""
