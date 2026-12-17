# External Datasets Verification

## 1. `joecwales/whiteglove-medical-medlineplus-2025` (Hugging Face)
- **URL**: `https://huggingface.co/datasets/joecwales/whiteglove-medical-medlineplus-2025`
- **Status**: Accessible via Hugging Face API (`HTTP 200`, `private: false`, `gated: false`, `disabled: false`).
- **License**: Tagged `license:other` in Hugging Face metadata.
- **Files**: `.gitattributes`, `README.md`, `data/train.jsonl`, `data/validation.jsonl`, `manifest.json`, `pipeline/export_training_set.py`, `pipeline/rechunk_medical.py`, `pipeline/zim_extractor.py`.
- **Decision**: **Not ingested.** The dataset carries `license:other` (unclear redistribution/public-domain status relative to direct NLM MedlinePlus `/lab-tests/` pages) and is pre-chunked for SFT/training. Instead, MediExplain AI fetches and stores the 12 public-domain MedlinePlus `/lab-tests/` pages directly in `data/reference/`.

## 2. `saibhossain/rag-practice` (Kaggle)
- **URL**: `https://www.kaggle.com/datasets/saibhossain/rag-practice`
- **Status**: Accessible via Kaggle API (`HTTP 200`, `totalBytesNullable: 47766161`).
- **License**: `Apache 2.0`
- **Contents**: Multi-domain research paper PDFs for general RAG experimentation (not clinical lab test references or MedlinePlus pages).
- **Decision**: **Not ingested.** Off-domain for MedlinePlus lab-test explanations; MediExplain AI uses the 12 directly fetched MedlinePlus pages and synthetic sample lab reports in `data/samples/`.
