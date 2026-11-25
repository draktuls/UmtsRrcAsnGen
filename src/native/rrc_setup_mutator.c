/* Structure-aware AFL++ mutator for standalone R19 RRCConnectionSetup UPER. */
#include "RRCConnectionSetup.h"
#include "BIT_STRING.h"
#include "BOOLEAN.h"
#include "NativeEnumerated.h"
#include "NULL.h"
#include "asn_SEQUENCE_OF.h"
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

enum { MAX_EDITS = 4, MAX_INIT_DEPTH = 64, MAX_INIT_NODES = 256 };
typedef enum { PRIMITIVE, LIST, OPTIONAL, CHOICE, CROSSOVER, RAW } operation_t;
typedef struct {
    uint64_t random;
    unsigned char *output;
    unsigned char *scratch;
    size_t output_capacity;
    size_t scratch_capacity;
    char description[128];
} mutator_t;

typedef struct {
    const asn_TYPE_descriptor_t *type;
    const asn_TYPE_member_t *member;
    void *value;
    void *slot;
    int optional;
} node_t;

typedef struct {
    mutator_t *state;
    operation_t operation;
    node_t picked;
    size_t count;
    const node_t *match;
} search_t;

static uint64_t random_number(mutator_t *state) {
    uint64_t x = state->random;
    x ^= x >> 12;
    x ^= x << 25;
    x ^= x >> 27;
    state->random = x;
    return x * UINT64_C(2685821657736338717);
}

static size_t pick(mutator_t *state, size_t count) {
    return (size_t)(random_number(state) % count);
}

static const asn_per_constraints_t *per_constraints(node_t node) {
    if (node.member && node.member->encoding_constraints.per_constraints)
        return node.member->encoding_constraints.per_constraints;
    return node.type->encoding_constraints.per_constraints;
}

static int is_list(const asn_TYPE_operation_t *op) {
    return op == &asn_OP_SEQUENCE_OF || op == &asn_OP_SET_OF;
}

static node_t child_node(const asn_TYPE_member_t *member, void *value, int optional) {
    void *slot = (char *)value + member->memb_offset;
    node_t child = {member->type, member, slot, NULL, optional};
    if (member->flags & ATF_POINTER) {
        child.slot = slot;
        memcpy(&child.value, slot, sizeof(child.value));
    }
    return child;
}

static void set_pointer(node_t node, void *value) {
    memcpy(node.slot, &value, sizeof(value));
}

static void free_value(node_t node) {
    if (node.value) ASN_STRUCT_FREE(*node.type, node.value);
}

static void size_bounds(node_t node, size_t limit, size_t *low, size_t *high) {
    const asn_per_constraints_t *per = per_constraints(node);
    *low = 0;
    *high = limit;
    if (!per) return;
    if (per->size.flags & (APC_CONSTRAINED | APC_SEMI_CONSTRAINED))
        *low = (size_t)per->size.lower_bound;
    if ((per->size.flags & APC_CONSTRAINED) && (size_t)per->size.upper_bound < limit)
        *high = (size_t)per->size.upper_bound;
}

static size_t struct_size(const asn_TYPE_descriptor_t *type) {
    const asn_TYPE_operation_t *op = type->op;
    if (op == &asn_OP_SEQUENCE) return ((const asn_SEQUENCE_specifics_t *)type->specifics)->struct_size;
    if (op == &asn_OP_CHOICE) return ((const asn_CHOICE_specifics_t *)type->specifics)->struct_size;
    if (is_list(op)) return ((const asn_SET_OF_specifics_t *)type->specifics)->struct_size;
    if (op == &asn_OP_BIT_STRING) return sizeof(BIT_STRING_t);
    if (op == &asn_OP_OCTET_STRING) return sizeof(OCTET_STRING_t);
    if (op == &asn_OP_NativeInteger || op == &asn_OP_NativeEnumerated) return sizeof(long);
    if (op == &asn_OP_INTEGER) return sizeof(INTEGER_t);
    if (op == &asn_OP_BOOLEAN) return sizeof(BOOLEAN_t);
    if (op == &asn_OP_NULL) return sizeof(NULL_t);
    return 0;
}

static int integer_bounds(node_t node, intmax_t *low, intmax_t *high) {
    const asn_per_constraints_t *per = per_constraints(node);
    const asn_INTEGER_specifics_t *specs = node.type->specifics;
    *low = -4096;
    *high = 4096;
    if (specs && specs->field_unsigned) *low = 0;
    if (per && (per->value.flags & (APC_CONSTRAINED | APC_SEMI_CONSTRAINED)))
        *low = per->value.lower_bound;
    if (per && (per->value.flags & APC_CONSTRAINED)) {
        *high = per->value.upper_bound;
        if (specs && specs->field_unsigned && *high < 0)
            *high = (unsigned long)*high > INTMAX_MAX ? INTMAX_MAX : (unsigned long)*high;
    }
    return *low <= *high;
}

static int set_integer(node_t node, intmax_t value) {
    if (node.type->op == &asn_OP_INTEGER) return asn_imax2INTEGER(node.value, value) == 0;
    const asn_INTEGER_specifics_t *specs = node.type->specifics;
    if (specs && specs->field_unsigned)
        *(unsigned long *)node.value = (unsigned long)value;
    else
        *(long *)node.value = (long)value;
    return 1;
}

static intmax_t random_integer(mutator_t *state, intmax_t low, intmax_t high) {
    uintmax_t width = (uintmax_t)high - (uintmax_t)low;
    uintmax_t offset = random_number(state);
    if (width != UINTMAX_MAX) offset %= width + 1;
    if (offset <= INTMAX_MAX) return low + (intmax_t)offset;
    return (low + INTMAX_MAX) + (intmax_t)(offset - INTMAX_MAX - 1) + 1;
}

static size_t string_length(node_t node) {
    if (node.type->op == &asn_OP_BIT_STRING) {
        const BIT_STRING_t *bits = node.value;
        return bits->size * 8 - (size_t)bits->bits_unused;
    }
    return ((const OCTET_STRING_t *)node.value)->size;
}

static int resize_string(mutator_t *state, node_t node, size_t length) {
    int bit_string = node.type->op == &asn_OP_BIT_STRING;
    BIT_STRING_t *bits = node.value;
    OCTET_STRING_t *octets = node.value;
    size_t old_size = bit_string ? bits->size : octets->size;
    size_t size = bit_string ? (length + 7) / 8 : length;
    uint8_t *buffer = realloc(bit_string ? bits->buf : octets->buf, size + 1);
    if (!buffer) return 0;
    for (size_t i = old_size; i < size; ++i) buffer[i] = (uint8_t)random_number(state);
    buffer[size] = 0;
    if (bit_string) {
        bits->buf = buffer;
        bits->size = size;
        bits->bits_unused = (int)(size * 8 - length);
        if (size) buffer[size - 1] &= (uint8_t)(0xffu << bits->bits_unused);
    } else {
        octets->buf = buffer;
        octets->size = size;
    }
    return 1;
}

/* Fill a fresh subtree with required members and schema-constrained values. */
static int initialize(mutator_t *state, node_t node, unsigned depth, unsigned *budget) {
    if (depth >= MAX_INIT_DEPTH || !*budget) return 0;
    --*budget;
    if (!node.value) {
        size_t size = struct_size(node.type);
        if (!size || !node.slot) return 0;
        node.value = calloc(1, size);
        if (!node.value) return 0;
        set_pointer(node, node.value);
    }
    const asn_TYPE_operation_t *op = node.type->op;
    if (op == &asn_OP_SEQUENCE) {
        const asn_SEQUENCE_specifics_t *specs = node.type->specifics;
        unsigned count = specs->first_extension < 0 ? node.type->elements_count : (unsigned)specs->first_extension;
        for (unsigned i = 0; i < count; ++i) {
            const asn_TYPE_member_t *member = &node.type->elements[i];
            if (member->optional || member->default_value_set) continue;
            if ((member->flags & ATF_OPEN_TYPE) ||
                !initialize(state, child_node(member, node.value, 0), depth + 1, budget)) return 0;
        }
        return 1;
    }
    if (op == &asn_OP_CHOICE) {
        unsigned count = node.type->elements_count;
        if (!count) return 0;
        unsigned next = 1 + (unsigned)pick(state, count);
        const asn_TYPE_member_t *member = &node.type->elements[next - 1];
        return !(member->flags & ATF_OPEN_TYPE) &&
               CHOICE_variant_set_presence(node.type, node.value, next) == 0 &&
               initialize(state, child_node(member, node.value, 0), depth + 1, budget);
    }
    if (is_list(op)) {
        const asn_TYPE_member_t *member = node.type->elements;
        size_t low, high;
        size_bounds(node, *budget, &low, &high);
        if (low > high || (member->flags & ATF_OPEN_TYPE)) return 0;
        if (low == 0 && high && pick(state, 2)) low = 1;
        for (size_t i = 0; i < low; ++i) {
            void *value = NULL;
            node_t item = {member->type, member, NULL, &value, 0};
            if (!initialize(state, item, depth + 1, budget) || ASN_SEQUENCE_ADD(node.value, value)) {
                item.value = value;
                free_value(item);
                return 0;
            }
        }
        return 1;
    }
    if (op == &asn_OP_BIT_STRING || op == &asn_OP_OCTET_STRING) {
        size_t low, high;
        size_bounds(node, 8192, &low, &high);
        if (low > high) return 0;
        size_t range = high - low;
        return resize_string(state, node, low + pick(state, 1 + (range < 8 ? range : 8)));
    }
    if (op == &asn_OP_NativeInteger || op == &asn_OP_INTEGER) {
        intmax_t low, high;
        return integer_bounds(node, &low, &high) && set_integer(node, random_integer(state, low, high));
    }
    if (op == &asn_OP_NativeEnumerated) {
        const asn_INTEGER_specifics_t *specs = node.type->specifics;
        if (!specs || specs->map_count <= 0) return 0;
        *(long *)node.value = specs->value2enum[pick(state, specs->map_count)].nat_value;
        return 1;
    }
    if (op == &asn_OP_BOOLEAN) {
        *(BOOLEAN_t *)node.value = (BOOLEAN_t)pick(state, 2);
        return 1;
    }
    return op == &asn_OP_NULL;
}

static int eligible(const search_t *search, node_t node) {
    const asn_TYPE_operation_t *op = node.type->op;
    if (search->operation == OPTIONAL) return node.optional && node.slot;
    if (!node.value) return 0;
    switch (search->operation) {
    case PRIMITIVE:
        return op == &asn_OP_BOOLEAN || op == &asn_OP_BIT_STRING || op == &asn_OP_OCTET_STRING ||
               op == &asn_OP_NativeInteger || op == &asn_OP_INTEGER || op == &asn_OP_NativeEnumerated;
    case LIST: {
        if (!is_list(op)) return 0;
        size_t low, high;
        const asn_anonymous_sequence_ *list = _A_CSEQUENCE_FROM_VOID(node.value);
        size_bounds(node, INT_MAX - 1, &low, &high);
        return (size_t)list->count != low || (size_t)list->count < high || list->count >= 2;
    }
    case CHOICE: return op == &asn_OP_CHOICE && node.type->elements_count > 1;
    case CROSSOVER:
        if (!node.member || !struct_size(node.type)) return 0;
        if (!search->match) return 1;
        return node.type == search->match->type &&
               per_constraints(node) == per_constraints(*search->match) &&
               node.type->op->compare_struct(node.type, node.value, search->match->value) != 0;
    case RAW: return op == &asn_OP_BIT_STRING && string_length(node) > 0;
    case OPTIONAL: break;
    }
    return 0;
}

static void walk(search_t *search, node_t node) {
    if (eligible(search, node) && pick(search->state, ++search->count) == 0)
        search->picked = node;
    if (!node.value) return;
    const asn_TYPE_operation_t *op = node.type->op;
    if (op == &asn_OP_SEQUENCE) {
        const asn_SEQUENCE_specifics_t *specs = node.type->specifics;
        for (unsigned i = 0; i < node.type->elements_count; ++i) {
            const asn_TYPE_member_t *member = &node.type->elements[i];
            if (member->flags & ATF_OPEN_TYPE) continue;
            int optional = member->optional || member->default_value_set ||
                           (specs->first_extension >= 0 && i >= (unsigned)specs->first_extension);
            walk(search, child_node(member, node.value, optional));
        }
    } else if (op == &asn_OP_CHOICE) {
        unsigned which = CHOICE_variant_get_presence(node.type, node.value);
        if (which && which <= node.type->elements_count) {
            const asn_TYPE_member_t *member = &node.type->elements[which - 1];
            if (!(member->flags & ATF_OPEN_TYPE)) walk(search, child_node(member, node.value, 0));
        }
    } else if (is_list(op)) {
        asn_anonymous_sequence_ *list = _A_SEQUENCE_FROM_VOID(node.value);
        const asn_TYPE_member_t *member = node.type->elements;
        for (int i = 0; i < list->count; ++i) {
            node_t child = {member->type, member, list->array[i], &list->array[i], 0};
            walk(search, child);
        }
    }
}

static node_t select_node(mutator_t *state, node_t root, operation_t operation, const node_t *match) {
    search_t search = { .state = state, .operation = operation, .match = match };
    walk(&search, root);
    return search.picked;
}

static int mutate_string(mutator_t *state, node_t node, size_t capacity) {
    size_t length = string_length(node);
    size_t low, high;
    int bit_string = node.type->op == &asn_OP_BIT_STRING;
    size_bounds(node, bit_string ? capacity * 8 : capacity, &low, &high);
    unsigned operation = (unsigned)pick(state, bit_string ? 2 : 3);
    if ((!length || operation == 1) && low < high) {
        size_t sizes[] = {low, high, length > low ? length - 1 : low,
                          length < high ? length + 1 : high, low + pick(state, high - low + 1)};
        size_t next = sizes[pick(state, sizeof(sizes) / sizeof(*sizes))];
        if (bit_string && pick(state, 4) == 0) {
            const asn_per_constraints_t *per = per_constraints(node);
            if (per && (per->size.flags & (APC_CONSTRAINED | APC_EXTENSIBLE)) ==
                       (APC_CONSTRAINED | APC_EXTENSIBLE)) {
                if (low && pick(state, 2)) next = low - 1;
                else if (high < capacity * 8) next = high + 1;
            }
        }
        if (next != length) return resize_string(state, node, next);
    } else if (bit_string && operation == 1) {
        const asn_per_constraints_t *per = per_constraints(node);
        if (per && (per->size.flags & APC_EXTENSIBLE) && high < capacity * 8)
            return resize_string(state, node, high + 1);
    }
    if (!length) return 0;
    if (bit_string) {
        size_t index = pick(state, length);
        ((BIT_STRING_t *)node.value)->buf[index / 8] ^= (uint8_t)(0x80u >> (index % 8));
        return 1;
    }
    OCTET_STRING_t *octets = node.value;
    size_t to = pick(state, length);
    if (operation == 2 && length > 1) {
        size_t from = pick(state, length - 1);
        if (from >= to) ++from;
        size_t count = 1 + pick(state, length - (from > to ? from : to));
        if (memcmp(octets->buf + to, octets->buf + from, count)) {
            memmove(octets->buf + to, octets->buf + from, count);
            return 1;
        }
    }
    octets->buf[to] ^= (uint8_t)(1 + pick(state, 255));
    return 1;
}

static int mutate_primitive(mutator_t *state, node_t node, size_t capacity) {
    const asn_TYPE_operation_t *op = node.type->op;
    if (op == &asn_OP_BIT_STRING || op == &asn_OP_OCTET_STRING)
        return mutate_string(state, node, capacity);
    if (op == &asn_OP_BOOLEAN) {
        BOOLEAN_t *value = node.value;
        *value = !*value;
        return 1;
    }
    if (op == &asn_OP_NativeEnumerated) {
        const asn_INTEGER_specifics_t *specs = node.type->specifics;
        if (!specs || specs->map_count < 2) return 0;
        long *value = node.value;
        size_t next = pick(state, specs->map_count);
        if (specs->value2enum[next].nat_value == *value) next = (next + 1) % specs->map_count;
        *value = specs->value2enum[next].nat_value;
        return 1;
    }
    intmax_t low, high, current;
    if (!integer_bounds(node, &low, &high) || low == high) return 0;
    if (op == &asn_OP_INTEGER) {
        if (asn_INTEGER2imax(node.value, &current)) return 0;
    } else {
        const asn_INTEGER_specifics_t *specs = node.type->specifics;
        if (specs && specs->field_unsigned) {
            unsigned long value = *(unsigned long *)node.value;
            if (value > INTMAX_MAX) return 0;
            current = (intmax_t)value;
        } else {
            current = *(long *)node.value;
        }
    }
    intmax_t values[] = {low, high, low + 1, high - 1,
                         current > low ? current - 1 : low,
                         current < high ? current + 1 : high,
                         random_integer(state, low, high)};
    intmax_t next = values[pick(state, sizeof(values) / sizeof(*values))];
    if (next == current) next = current == low ? high : low;
    return set_integer(node, next);
}

static void *clone_value(node_t node) {
    void *encoding = NULL;
    void *copy = NULL;
    ssize_t size = uper_encode_to_new_buffer(node.type, NULL, node.value, &encoding);
    if (size > 0) {
        asn_dec_rval_t decoded = uper_decode_complete(NULL, node.type, &copy, encoding, (size_t)size);
        if (decoded.code != RC_OK || decoded.consumed != (size_t)size) {
            if (copy) ASN_STRUCT_FREE(*node.type, copy);
            copy = NULL;
        }
    }
    free(encoding);
    return copy;
}

static int mutate_list(mutator_t *state, node_t node) {
    asn_anonymous_sequence_ *list = _A_SEQUENCE_FROM_VOID(node.value);
    const asn_TYPE_member_t *member = node.type->elements;
    size_t count = (size_t)list->count;
    size_t low, high;
    enum { INSERT, REMOVE, DUPLICATE, REORDER } actions[4];
    size_t actions_count = 0;
    size_bounds(node, INT_MAX - 1, &low, &high);
    if (count < high) actions[actions_count++] = INSERT;
    if (count > low) actions[actions_count++] = REMOVE;
    if (count && count < high) actions[actions_count++] = DUPLICATE;
    if (count >= 2) actions[actions_count++] = REORDER;
    if (!actions_count) return 0;
    int action = actions[pick(state, actions_count)];
    size_t index = count ? pick(state, count) : 0;
    if (action == REMOVE) {
        void *old = list->array[index];
        asn_sequence_del(list, (int)index, 0);
        ASN_STRUCT_FREE(*member->type, old);
        return 1;
    }
    if (action == REORDER) {
        size_t other = pick(state, count - 1);
        if (other >= index) ++other;
        void *first = list->array[index];
        list->array[index] = list->array[other];
        list->array[other] = first;
        return 1;
    }
    void *value = NULL;
    node_t item = {member->type, member, NULL, &value, 0};
    if (action == DUPLICATE) {
        item.value = list->array[index];
        value = clone_value(item);
    } else {
        unsigned budget = MAX_INIT_NODES;
        if (!initialize(state, item, 0, &budget)) {
            item.value = value;
            free_value(item);
            return 0;
        }
    }
    if (!value) return 0;
    if (ASN_SEQUENCE_ADD(list, value)) {
        ASN_STRUCT_FREE(*member->type, value);
        return 0;
    }
    size_t at = pick(state, count + 1);
    memmove(list->array + at + 1, list->array + at, (count - at) * sizeof(*list->array));
    list->array[at] = value;
    return 1;
}

static int mutate_optional(mutator_t *state, node_t node, size_t capacity) {
    const asn_TYPE_member_t *member = node.member;
    int defaulted = node.value && member->default_value_cmp && member->default_value_cmp(node.value) == 0;
    if (!(member->flags & ATF_POINTER)) {
        if (!member->default_value_set) return 0;
        if (node.value && !defaulted) {
            void *slot = node.value;
            return member->default_value_set(&slot) == 0;
        }
        if (member->default_value_set(&node.value)) return 0;
        search_t search = { .state = state, .operation = PRIMITIVE };
        walk(&search, node);
        return search.count && mutate_primitive(state, search.picked, capacity);
    }
    if (node.value) {
        free_value(node);
        set_pointer(node, NULL);
        return 1;
    }
    node.value = NULL;
    unsigned budget = MAX_INIT_NODES;
    if (!initialize(state, node, 0, &budget)) return 0;
    memcpy(&node.value, node.slot, sizeof(node.value));
    if (member->default_value_cmp && member->default_value_cmp(node.value) == 0) {
        search_t search = { .state = state, .operation = PRIMITIVE };
        walk(&search, node);
        if (!search.count || !mutate_primitive(state, search.picked, capacity)) return 0;
    }
    return 1;
}

static int mutate_choice(mutator_t *state, node_t node) {
    unsigned active = CHOICE_variant_get_presence(node.type, node.value);
    unsigned next = 0;
    for (unsigned attempt = 0; attempt < node.type->elements_count * 2; ++attempt) {
        unsigned candidate = 1 + (unsigned)pick(state, node.type->elements_count);
        if (candidate != active && !(node.type->elements[candidate - 1].flags & ATF_OPEN_TYPE)) {
            next = candidate;
            break;
        }
    }
    if (!next) return 0;
    const asn_TYPE_member_t *member = &node.type->elements[next - 1];
    unsigned budget = MAX_INIT_NODES;
    return !(member->flags & ATF_OPEN_TYPE) &&
           CHOICE_variant_set_presence(node.type, node.value, next) == 0 &&
           initialize(state, child_node(member, node.value, 0), 0, &budget);
}

static int crossover(node_t node, node_t donor) {
    if (!donor.value) return 0;
    void *copy = clone_value(donor);
    if (!copy) return 0;
    if (node.slot) {
        free_value(node);
        set_pointer(node, copy);
    } else {
        ASN_STRUCT_RESET(*node.type, node.value);
        memcpy(node.value, copy, struct_size(node.type));
        free(copy);
    }
    return 1;
}

static node_t decode_setup(const unsigned char *buffer, size_t size, unsigned char *scratch) {
    node_t node = { .type = &asn_DEF_RRCConnectionSetup };
    asn_dec_rval_t decoded = uper_decode(NULL, node.type, &node.value, buffer, size, 0, 0);
    if (decoded.code == RC_OK && (decoded.consumed + 7) / 8 == size &&
        asn_check_constraints(node.type, node.value, NULL, NULL) == 0) {
        asn_enc_rval_t encoded = uper_encode_to_buffer(node.type, NULL, node.value, scratch, size);
        if (encoded.encoded > 0 && (size_t)encoded.encoded == decoded.consumed &&
            !memcmp(buffer, scratch, size)) return node;
    }
    free_value(node);
    node.value = NULL;
    return node;
}

static int mutate_tree(mutator_t *state, node_t root, node_t donor,
                       operation_t operation, size_t capacity) {
    node_t node = select_node(state, root, operation, NULL);
    if (!node.type) return 0;
    switch (operation) {
    case PRIMITIVE: return mutate_primitive(state, node, capacity);
    case LIST: return mutate_list(state, node);
    case OPTIONAL: return mutate_optional(state, node, capacity);
    case CHOICE: return mutate_choice(state, node);
    case CROSSOVER: {
        if (!donor.value) return 0;
        node_t from = select_node(state, donor, CROSSOVER, &node);
        return crossover(node, from);
    }
    case RAW: return 0;
    }
    return 0;
}

static asn_enc_rval_t encode_setup(node_t root, unsigned char *buffer, size_t capacity) {
    return uper_encode_to_buffer(root.type, NULL, root.value, buffer, capacity);
}

static unsigned char bit_mask(size_t bit) {
    return (unsigned char)(0x80u >> (bit % 8));
}

static void put_bit(unsigned char *buffer, size_t bit, int value) {
    unsigned char mask = bit_mask(bit);
    if (value) buffer[bit / 8] |= mask;
    else buffer[bit / 8] &= (unsigned char)~mask;
}

/* Locate a BIT STRING in UPER by re-encoding a one-bit probe. This also
 * works for fixed sizes, which have no length determinant to corrupt. */
static size_t malformed_bit_length(mutator_t *state, unsigned char *buffer, size_t size,
                                   size_t capacity) {
    node_t root = decode_setup(buffer, size, state->scratch);
    if (!root.value) return 0;
    node_t node = select_node(state, root, RAW, NULL);
    size_t difference = SIZE_MAX;
    size_t length = 0;
    const asn_per_constraints_t *per = NULL;
    asn_enc_rval_t encoded = { .encoded = -1 };
    if (node.value) {
        BIT_STRING_t *bits = node.value;
        length = string_length(node);
        per = per_constraints(node);
        bits->buf[(length - 1) / 8] ^= bit_mask(length - 1);
        encoded = encode_setup(root, state->scratch, size);
    }
    free_value(root);
    if (encoded.encoded <= 0 || ((size_t)encoded.encoded + 7) / 8 != size) return 0;
    size_t wire_bits = (size_t)encoded.encoded;
    for (size_t i = 0; i < size; ++i) {
        unsigned byte = buffer[i] ^ state->scratch[i];
        if (!byte) continue;
        if (difference != SIZE_MAX || (byte & (byte - 1))) return 0;
        for (unsigned b = 0; b < 8; ++b) {
            if (byte & bit_mask(b)) difference = i * 8 + b;
        }
    }
    if (difference >= wire_bits) return 0;
    if (per && per->size.flags == APC_CONSTRAINED && per->size.effective_bits > 0 &&
        per->size.effective_bits < 16 && length && length < 16384) {
        size_t width = (size_t)per->size.effective_bits;
        unsigned long span = (unsigned long)per->size.upper_bound - (unsigned long)per->size.lower_bound;
        if (span + 1 < (1ul << width) && difference + 1 >= length + width) {
            size_t start = difference + 1 - length - width;
            unsigned long invalid = span + 1;
            unsigned long observed = 0;
            for (size_t i = 0; i < width; ++i)
                observed = (observed << 1) | !!(buffer[(start + i) / 8] & bit_mask(start + i));
            if (observed == length - (size_t)per->size.lower_bound) {
                for (size_t i = 0; i < width; ++i)
                    put_bit(buffer, start + i, (invalid >> (width - i - 1)) & 1);
                return size;
            }
        }
    }
    if (wire_bits > 1 && (wire_bits == capacity * 8 || pick(state, 2))) {
        for (size_t i = difference; i + 1 < wire_bits; ++i)
            put_bit(buffer, i, buffer[(i + 1) / 8] & bit_mask(i + 1));
        --wire_bits;
    } else if (wire_bits < capacity * 8) {
        if (wire_bits % 8 == 0) buffer[size] = 0;
        for (size_t i = wire_bits++; i > difference + 1; --i)
            put_bit(buffer, i, buffer[(i - 1) / 8] & bit_mask(i - 1));
        put_bit(buffer, difference + 1, 1);
    } else {
        return 0;
    }
    for (size_t i = wire_bits; i % 8; ++i) put_bit(buffer, i, 0);
    return (wire_bits + 7) / 8;
}

static size_t mutate_raw(mutator_t *state, unsigned char *buffer, size_t size, size_t capacity,
                         const char **description) {
    if (pick(state, 2) == 0) {
        size_t next = malformed_bit_length(state, buffer, size, capacity);
        if (next) {
            *description = "bit-length";
            return next;
        }
    }
    *description = "raw";
    switch (pick(state, 4)) {
    case 0:
        if (size > 1) return size - 1 - pick(state, size - 1);
        break;
    case 1:
        if (size < capacity) {
            buffer[size] = (unsigned char)random_number(state);
            return size + 1;
        }
        break;
    case 2:
        if (size) buffer[pick(state, size)] ^= (unsigned char)(1 + pick(state, 255));
        return size;
    default: break;
    }
    buffer[pick(state, size)] ^= bit_mask(pick(state, 8));
    return size;
}

static operation_t choose_operation(mutator_t *state) {
    static const unsigned weights[] = {30, 20, 15, 15, 10, 10};
    size_t roll = pick(state, 100);
    for (unsigned i = 0; i < sizeof(weights) / sizeof(*weights); ++i) {
        if (roll < weights[i]) return (operation_t)i;
        roll -= weights[i];
    }
    return RAW;
}

static int reserve(unsigned char **buffer, size_t *capacity, size_t required) {
    if (*capacity >= required) return 1;
    unsigned char *next = realloc(*buffer, required);
    if (!next) return 0;
    *buffer = next;
    *capacity = required;
    return 1;
}

static void describe_edit(mutator_t *state, const char *edit) {
    size_t used = strlen(state->description);
    snprintf(state->description + used, sizeof(state->description) - used, "%s%s", used ? "+" : "", edit);
}

struct afl_state;

API void *afl_custom_init(struct afl_state *afl, unsigned int seed) {
    (void)afl;
    mutator_t *state = calloc(1, sizeof(*state));
    if (state) state->random = UINT64_C(0x9e3779b97f4a7c15) + seed;
    return state;
}

API size_t afl_custom_fuzz(void *data, unsigned char *buffer, size_t size,
                           unsigned char **out, unsigned char *add_buf,
                           size_t add_size, size_t max_size) {
    static const char *const names[] = {"primitive", "list", "optional", "choice", "crossover"};
    mutator_t *state = data;
    state->description[0] = '\0';
    *out = buffer;
    if (!size || size > max_size || max_size > SIZE_MAX / 8 ||
        !reserve(&state->output, &state->output_capacity, max_size) ||
        !reserve(&state->scratch, &state->scratch_capacity, max_size)) return 0;

    memcpy(state->output, buffer, size);
    size_t current_size = size;
    unsigned raw_edits = 0;
    unsigned edits = 1;
    while (edits < MAX_EDITS && pick(state, 100) < 45) ++edits;
    node_t donor = {0};
    int donor_tried = 0;
    for (unsigned i = 0; i < edits; ++i) {
        operation_t operation = choose_operation(state);
        if (operation == RAW) {
            ++raw_edits;
            continue;
        }
        if (operation == CROSSOVER && !donor_tried) {
            if (add_buf && add_size && add_size <= max_size)
                donor = decode_setup(add_buf, add_size, state->scratch);
            donor_tried = 1;
        }
        node_t root = decode_setup(state->output, current_size, state->scratch);
        if (!root.value) continue;
        if (mutate_tree(state, root, donor, operation, max_size) &&
            asn_check_constraints(root.type, root.value, NULL, NULL) == 0) {
            asn_enc_rval_t encoded = encode_setup(root, state->scratch, max_size);
            if (encoded.encoded > 0) {
                size_t next = ((size_t)encoded.encoded + 7) / 8;
                if (next != current_size || memcmp(state->output, state->scratch, next)) {
                    memcpy(state->output, state->scratch, next);
                    current_size = next;
                    describe_edit(state, names[operation]);
                }
            }
        }
        free_value(root);
    }
    free_value(donor);
    for (unsigned i = 0; i < raw_edits; ++i) {
        const char *description;
        current_size = mutate_raw(state, state->output, current_size, max_size, &description);
        describe_edit(state, description);
    }
    if (current_size == size && !memcmp(state->output, buffer, size)) {
        state->description[0] = '\0';
        return 0;
    }
    *out = state->output;
    return current_size;
}

API const char *afl_custom_describe(void *data, size_t max_length) {
    mutator_t *state = data;
    if (!max_length) return "";
    if (max_length < sizeof(state->description)) state->description[max_length - 1] = '\0';
    return state->description;
}

API void afl_custom_deinit(void *data) {
    mutator_t *state = data;
    if (!state) return;
    free(state->output);
    free(state->scratch);
    free(state);
}
