/* AFL++ custom mutator for scalar boundaries in complete, typed UPER values. */
#include "codec_types.h"
#include "BOOLEAN.h"
#include "NativeEnumerated.h"
#include "constr_CHOICE.h"
#include "constr_SEQUENCE.h"
#include "constr_SEQUENCE_OF.h"
#include "constraints.h"
#include "per_decoder.h"
#include "per_encoder.h"

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

/* The mutator does not access AFL++ internals. */
struct afl_state;
typedef struct {
    const asn_TYPE_descriptor_t *root;
    const char *field;
    uint32_t random;
} mutator_t;

typedef struct {
    mutator_t *state;
    size_t candidates;
    void *address;
    long replacement;
    int is_boolean;
} selection_t;

/* Reservoir sampling avoids building a list of paths for large SIBs. */
static void consider(selection_t *s, void *address, long replacement, int is_boolean) {
    uint32_t x = s->state->random;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    s->state->random = x;
    if (x % ++s->candidates == 0) {
        s->address = address;
        s->replacement = replacement;
        s->is_boolean = is_boolean;
    }
}

static void visit(selection_t *s, const asn_TYPE_descriptor_t *td, void *value,
                  const char *field, const asn_per_constraints_t *per);

static void visit_member(selection_t *s, const asn_TYPE_member_t *member, void *parent) {
    void *child = (char *)parent + member->memb_offset;
    if (member->flags & ATF_OPEN_TYPE) return;
    if (member->flags & ATF_POINTER) memcpy(&child, child, sizeof(child));
    if (child) visit(s, member->type, child, member->name, member->encoding_constraints.per_constraints);
}

static void visit(selection_t *s, const asn_TYPE_descriptor_t *td, void *value,
                  const char *field, const asn_per_constraints_t *per) {
    const asn_TYPE_operation_t *op = td->op;
    long low, high;
    const asn_INTEGER_enum_map_t *enum_map = NULL;
    if (op == &asn_OP_SEQUENCE) {
        for (unsigned i = 0; i < td->elements_count; ++i)
            visit_member(s, &td->elements[i], value);
        return;
    }
    if (op == &asn_OP_CHOICE) {
        unsigned active = CHOICE_variant_get_presence(td, value);
        if (active && active <= td->elements_count) visit_member(s, &td->elements[active - 1], value);
        return;
    }
    if (op == &asn_OP_SEQUENCE_OF || op == &asn_OP_SET_OF) {
        const asn_anonymous_set_ *list = _A_CSET_FROM_VOID(value);
        const asn_TYPE_member_t *item = td->elements;
        for (int i = 0; i < list->count; ++i)
            visit(s, item->type, list->array[i], field, item->encoding_constraints.per_constraints);
        return;
    }
    if (s->state->field && strcmp(field, s->state->field)) return;
    if (op == &asn_OP_BOOLEAN) {
        consider(s, value, !*(BOOLEAN_t *)value, 1);
        return;
    }
    if (op == &asn_OP_NativeInteger) {
        const asn_INTEGER_specifics_t *specs = td->specifics;
        if (specs && specs->field_unsigned) return;
        if (!per) per = td->encoding_constraints.per_constraints;
        if (!per || per->value.flags != APC_CONSTRAINED) return;
        low = per->value.lower_bound;
        high = per->value.upper_bound;
    } else if (op == &asn_OP_NativeEnumerated) {
        const asn_INTEGER_specifics_t *specs = td->specifics;
        if (!specs || !specs->value2enum) return;
        enum_map = specs->value2enum;
        low = 0;
        high = specs->map_count - 1;
    } else {
        return;
    }
    if (low >= high) return;
    long edges[] = {low, low + 1, high - 1, high};
    for (unsigned i = 0; i < 4; ++i) {
        if (i >= 2 && edges[i] <= low + 1) continue;
        long next = enum_map ? enum_map[edges[i]].nat_value : edges[i];
        if (next != *(long *)value) consider(s, value, next, 0);
    }
}

API void *afl_custom_init(struct afl_state *afl, unsigned int seed) {
    const char *type = getenv("RRC_MUTATOR_TYPE");
    const asn_TYPE_descriptor_t *root = rrc_descriptor(type ? type : "SysInfoType5");
    (void)afl;
    if (!root) {
        fprintf(stderr, "Unknown RRC_MUTATOR_TYPE '%s'\n", type);
        return NULL;
    }
    mutator_t *state = malloc(sizeof(*state));
    if (state) {
        state->root = root;
        state->field = getenv("RRC_MUTATOR_FIELD");
        state->random = seed ? seed : 1;
    }
    return state;
}

API size_t afl_custom_fuzz(void *data, unsigned char *buf, size_t size,
                           unsigned char **out_buf, unsigned char *add_buf,
                           size_t add_size, size_t max_size) {
    mutator_t *state = data;
    selection_t selection = {state};
    void *value = NULL;
    unsigned char *scratch = NULL;
    size_t written = 0;
    (void)add_buf;
    (void)add_size;
    *out_buf = buf;
    if (!size || !max_size) return 0;
    const asn_TYPE_descriptor_t *td = state->root;
    asn_dec_rval_t dec = uper_decode(NULL, td, &value, buf, size, 0, 0);
    if (dec.code != RC_OK || (dec.consumed + 7) / 8 != size) goto done;
    if (asn_check_constraints(td, value, NULL, NULL)) goto done;
    scratch = malloc(size);
    if (!scratch) goto done;
    /* Preserve unknown extensions and padding by skipping lossy decodes. */
    asn_enc_rval_t enc = uper_encode_to_buffer(td, NULL, value, scratch, size);
    if (enc.encoded < 0 || (size_t)enc.encoded != dec.consumed || memcmp(buf, scratch, size)) goto done;

    visit(&selection, td, value, td->name, NULL);
    if (!selection.address) goto done;
    if (selection.is_boolean)
        *(BOOLEAN_t *)selection.address = (BOOLEAN_t)selection.replacement;
    else
        *(long *)selection.address = selection.replacement;
    if (asn_check_constraints(td, value, NULL, NULL)) goto done;
    /* Return AFL's original writable buffer. Only commit a complete encoding. */
    enc = uper_encode_to_buffer(td, NULL, value, scratch, size < max_size ? size : max_size);
    if (enc.encoded <= 0) goto done;
    written = ((size_t)enc.encoded + 7) / 8;
    if (written == size && !memcmp(buf, scratch, size)) written = 0;
    if (written) memcpy(buf, scratch, written);
done:
    free(scratch);
    ASN_STRUCT_FREE(*td, value);
    return written;
}

API void afl_custom_splice_optout(void) {}

API void afl_custom_deinit(void *data) {
    free(data);
}
