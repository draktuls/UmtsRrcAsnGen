/* A BER value bridge for bulk tests. Only asn1c performs the reference UPER encode. */
#include "codec_types.h"
#include "ber_decoder.h"
#include "der_encoder.h"
#include "per_encoder.h"
#include "per_decoder.h"
#include "constraints.h"

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

API long long asn1c_rssize_max(void) { return (long long)RSSIZE_MAX; }

API int ber_to_uper(const char *name, const void *input, size_t size,
                    void *output, size_t capacity, size_t *bits) {
    asn_TYPE_descriptor_t *td = rrc_descriptor(name);
    void *value = NULL;
    asn_dec_rval_t dec;
    asn_enc_rval_t enc;
    char error[512]; size_t error_size = sizeof(error);
    int status = 0;
    if (!td) return -1;
    dec = ber_decode(NULL, td, &value, input, size);
    if (dec.code != RC_OK || dec.consumed != size) { status = -2; goto done; }
    if (asn_check_constraints(td, value, error, &error_size)) { status = -3; goto done; }
    memset(output, 0, capacity);
    enc = uper_encode_to_buffer(td, NULL, value, output, capacity);
    if (enc.encoded < 0) { status = -4; goto done; }
    *bits = (size_t)enc.encoded;
done:
    td->op->free_struct(td, value, ASFM_FREE_EVERYTHING);
    return status;
}

API int uper_to_der(const char *name, const void *input, size_t size,
                    void *output, size_t capacity, size_t *length, size_t *bits) {
    asn_TYPE_descriptor_t *td = rrc_descriptor(name);
    void *value = NULL;
    asn_dec_rval_t dec;
    asn_enc_rval_t enc;
    char error[512]; size_t error_size = sizeof(error);
    int status = 0;
    if (!td) return -1;
    dec = uper_decode(NULL, td, &value, input, size, 0, 0);
    if (dec.code != RC_OK) { status = -2; goto done; }
    if (asn_check_constraints(td, value, error, &error_size)) { status = -3; goto done; }
    enc = der_encode_to_buffer(td, value, output, capacity);
    if (enc.encoded < 0) { status = -4; goto done; }
    *length = (size_t)enc.encoded;
    *bits = dec.consumed;
done:
    td->op->free_struct(td, value, ASFM_FREE_EVERYTHING);
    return status;
}
