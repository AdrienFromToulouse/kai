from fakes import FakeBedrock, FakeS3Vectors, load_doc
from kai_core import config, retrieval, vectors
from kai_core.chunking import chunk_document

DATASHEET = "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt"
REGISTER = "08_eu_uk_health_claims_reference.md"


def test_index_is_created_with_titan_dimensions_and_payload_metadata():
    client = FakeS3Vectors()

    vectors.ensure_index(client=client)

    index = client.indexes[f"{config.VECTOR_BUCKET}/{config.VECTOR_INDEX}"]
    assert index["dimension"] == 1024
    assert index["distanceMetric"] == "cosine"
    assert index["metadataConfiguration"]["nonFilterableMetadataKeys"] == [
        "snippet",
        "line_range",
    ]


def test_ensure_index_is_idempotent():
    client = FakeS3Vectors()

    vectors.ensure_index(client=client)
    vectors.ensure_index(client=client)

    assert len(client.indexes) == 1


def test_put_chunks_carries_verbatim_snippet_and_provenance():
    client = FakeS3Vectors()
    chunks = chunk_document(DATASHEET, load_doc(DATASHEET))
    embeddings = [[0.1] * 1024 for _ in chunks]

    written = vectors.put_chunks(chunks, embeddings, client=client)

    assert written == len(chunks)
    stored = client.vectors[chunks[0].key]["metadata"]
    assert stored["source_file"] == DATASHEET
    assert stored["product"] == "moleqlar-vitamin-b-komplex"
    assert stored["doc_type"] == "datasheet"
    assert stored["snippet"] == chunks[0].text
    assert stored["line_range"] == chunks[0].line_range


def test_documents_with_no_product_use_the_metadata_sentinel():
    client = FakeS3Vectors()
    chunks = chunk_document(REGISTER, load_doc(REGISTER))

    vectors.put_chunks(chunks, [[0.1] * 1024 for _ in chunks], client=client)

    assert client.vectors[chunks[0].key]["metadata"]["product"] == "—"


def test_query_filters_are_only_sent_when_asked_for():
    client = FakeS3Vectors()

    vectors.query([0.1] * 1024, client=client)
    assert "filter" not in client.queries[0]

    vectors.query([0.1] * 1024, product="wellwoman-original", client=client)
    assert client.queries[1]["filter"] == {"product": {"$eq": "wellwoman-original"}}

    vectors.query([0.1] * 1024, product="x", doc_type="datasheet", client=client)
    assert client.queries[2]["filter"] == {
        "$and": [{"product": {"$eq": "x"}}, {"doc_type": {"$eq": "datasheet"}}]
    }


def test_search_embeds_the_query_then_returns_snippets_with_provenance():
    vectors_client = FakeS3Vectors()
    chunks = chunk_document(DATASHEET, load_doc(DATASHEET))
    vectors.put_chunks(chunks, [[0.1] * 1024 for _ in chunks], client=vectors_client)
    bedrock = FakeBedrock()

    results = retrieval.search(
        "how much B12", bedrock_client=bedrock, vectors_client=vectors_client
    )

    assert len(bedrock.embed_calls) == 1
    assert results[0].source_file == DATASHEET
    assert results[0].line_range
    assert results[0].snippet in load_doc(DATASHEET)


def test_sentinel_product_is_mapped_back_to_none_on_read():
    vectors_client = FakeS3Vectors()
    chunks = chunk_document(REGISTER, load_doc(REGISTER))
    vectors.put_chunks(chunks, [[0.1] * 1024 for _ in chunks], client=vectors_client)

    results = vectors.query([0.1] * 1024, client=vectors_client)

    assert results[0].product is None
