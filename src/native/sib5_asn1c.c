/* Independent C construction of UMTS SIB5; UPER, no BCCH/segmentation wrapper. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "SysInfoType5.h"
#include "PRACH-SystemInformation.h"
#include "SCCPCH-SystemInformation.h"
#include "FACH-PCH-Information.h"
#include "FACH-PCH-InformationList.h"
#include "CommonDynamicTF-Info.h"
#include "LogicalChannelByRB.h"
#include "ASCSetting-FDD.h"
#include "AccessServiceClass-FDD.h"
#include "per_encoder.h"
#include "per_decoder.h"
#include "constraints.h"

static void *alloc(size_t n) {
    void *p = calloc(1, n);
    if (!p) { perror("calloc"); exit(1); }
    return p;
}
#define NEW(type) ((type *)alloc(sizeof(type)))
#define ADD(list, item) do { if (ASN_SEQUENCE_ADD((list), (item))) exit(1); } while (0)

static void tfs(TransportFormatSet_t *t, int variant) {
    CommonTransChTFS_t *c = &t->choice.commonTransChTFS;
    int i, count = variant == 7 ? 2 : 1;
    t->present = TransportFormatSet_PR_commonTransChTFS;
    c->tti.present = CommonTransChTFS__tti_PR_tti10;
    for (i = 0; i < count; ++i) {
        CommonDynamicTF_Info_t *d = NEW(CommonDynamicTF_Info_t);
        OctetModeRLC_SizeInfoType2_t *rlc = &d->rlc_Size.choice.fdd.octetModeRLC_SizeInfoType2;
        int j, blocks[] = {0, 1, 2, 17, 18, 512};
        int n = variant == 3 ? 6 : variant == 2 ? 2 : 1;
        d->rlc_Size.present = CommonDynamicTF_Info__rlc_Size_PR_fdd;
        rlc->present = variant == 4 ? OctetModeRLC_SizeInfoType2_PR_sizeType2 :
                       variant == 5 ? OctetModeRLC_SizeInfoType2_PR_sizeType3 :
                                      OctetModeRLC_SizeInfoType2_PR_sizeType1;
        if (variant == 4) rlc->choice.sizeType2 = 63;
        else if (variant == 5) rlc->choice.sizeType3 = 56;
        else rlc->choice.sizeType1 = i ? 31 : 18; /* 192-bit RLC PDU */
        for (j = 0; j < n; ++j) {
            int b = n == 1 ? 1 : blocks[j];
            NumberOfTransportBlocks_t *v = NEW(NumberOfTransportBlocks_t);
            v->present = b == 0 ? NumberOfTransportBlocks_PR_zero :
                         b == 1 ? NumberOfTransportBlocks_PR_one :
                         b < 18 ? NumberOfTransportBlocks_PR_small : NumberOfTransportBlocks_PR_large;
            if (b > 1 && b < 18) v->choice.small = b;
            if (b >= 18) v->choice.large = b;
            ADD(&d->numberOfTbSizeList.list, v);
        }
        d->logicalChannelList.present = variant == 6 ? LogicalChannelList_PR_explicitList :
                                                       LogicalChannelList_PR_allSizes;
        if (variant == 6) {
            LogicalChannelByRB_t *rb = NEW(LogicalChannelByRB_t);
            rb->rb_Identity = 1;
            rb->logChOfRb = NEW(long);
            *rb->logChOfRb = 1;
            ADD(&d->logicalChannelList.choice.explicitList.list, rb);
        }
        ADD(&c->tti.choice.tti10.list, d);
    }
    c->semistaticTF_Information.channelCodingType.present = ChannelCodingType_PR_convolutional;
    c->semistaticTF_Information.channelCodingType.choice.convolutional = CodingRate_half;
    c->semistaticTF_Information.rateMatchingAttribute = 256;
    c->semistaticTF_Information.crc_Size = CRC_Size_crc16;
}

static TFCS_t *tfcs(int variant) {
    TFCS_t *v = NEW(TFCS_t);
    TFCS_ReconfAdd_t *a = &v->choice.normalTFCI_Signalling.choice.complete;
    int i, count = variant == 8 ? 4 : variant == 3 ? 6 : variant == 2 || variant == 7 ? 2 : 1;
    v->present = TFCS_PR_normalTFCI_Signalling;
    v->choice.normalTFCI_Signalling.present = ExplicitTFCS_Configuration_PR_complete;
    a->ctfcSize.present = TFCS_ReconfAdd__ctfcSize_PR_ctfc4Bit;
    for (i = 0; i < count; ++i) {
        TFCS_ReconfAdd__ctfcSize__ctfc4Bit__Member *m = NEW(TFCS_ReconfAdd__ctfcSize__ctfc4Bit__Member);
        m->ctfc4 = i;
        ADD(&a->ctfcSize.choice.ctfc4Bit.list, m);
    }
    return v;
}

static SysInfoType5_t *fixture(int variant) {
    SysInfoType5_t *s = NEW(SysInfoType5_t);
    PRACH_SystemInformation_t *p = NEW(PRACH_SystemInformation_t);
    SCCPCH_SystemInformation_t *d = NEW(SCCPCH_SystemInformation_t);
    s->sib6indicator = 0;
    s->pich_PowerOffset = 0;
    s->modeSpecificInfo.present = SysInfoType5__modeSpecificInfo_PR_fdd;
    s->modeSpecificInfo.choice.fdd.aich_PowerOffset = 0;
    p->prach_RACH_Info.modeSpecificInfo.present = PRACH_RACH_Info__modeSpecificInfo_PR_fdd;
    {
        struct PRACH_RACH_Info__modeSpecificInfo__fdd *f = &p->prach_RACH_Info.modeSpecificInfo.choice.fdd;
        f->availableSignatures.buf = alloc(2);
        f->availableSignatures.buf[0] = 0xff;
        f->availableSignatures.buf[1] = 0xff;
        f->availableSignatures.size = 2;
        f->availableSF = SF_PRACH_sfpr256;
        f->preambleScramblingCodeWordNumber = 0;
        f->puncturingLimit = PuncturingLimit_pl1;
        f->availableSubChannelNumbers.buf = alloc(2);
        f->availableSubChannelNumbers.buf[0] = 0xff;
        f->availableSubChannelNumbers.buf[1] = 0xf0;
        f->availableSubChannelNumbers.size = 2;
        f->availableSubChannelNumbers.bits_unused = 4;
    }
    p->transportChannelIdentity = 1;
    p->modeSpecificInfo.present = PRACH_SystemInformation__modeSpecificInfo_PR_fdd;
    d->secondaryCCPCH_Info.modeSpecificInfo.present = SecondaryCCPCH_Info__modeSpecificInfo_PR_fdd;
    {
        struct SecondaryCCPCH_Info__modeSpecificInfo__fdd *f = &d->secondaryCCPCH_Info.modeSpecificInfo.choice.fdd;
        f->dummy1 = PCPICH_UsageForChannelEst_mayBeUsed;
        f->sf_AndCodeNumber.present = SF256_AndCodeNumber_PR_sf256;
        f->sf_AndCodeNumber.choice.sf256 = 3;
        f->tfci_Existence = 1;
        f->positionFixedOrFlexible = PositionFixedOrFlexible_fixed;
    }
    if (variant) {
        FACH_PCH_Information_t *f = NEW(FACH_PCH_Information_t);
        p->rach_TransportFormatSet = NEW(TransportFormatSet_t);
        tfs(p->rach_TransportFormatSet, variant);
        p->rach_TFCS = tfcs(variant);
        tfs(&f->transportFormatSet, variant);
        f->transportChannelIdentity = 2;
        d->fach_PCH_InformationList = NEW(FACH_PCH_InformationList_t);
        ADD(&d->fach_PCH_InformationList->list, f);
        d->tfcs = tfcs(variant);
    }
    if (variant == 8) {
        ASCSetting_FDD_t *asc = NEW(ASCSetting_FDD_t);
        FACH_PCH_Information_t *pch = NEW(FACH_PCH_Information_t);
        int i;
        p->prach_RACH_Info.modeSpecificInfo.choice.fdd.availableSF = SF_PRACH_sfpr64;
        d->secondaryCCPCH_Info.modeSpecificInfo.choice.fdd.sf_AndCodeNumber.present = SF256_AndCodeNumber_PR_sf64;
        d->secondaryCCPCH_Info.modeSpecificInfo.choice.fdd.sf_AndCodeNumber.choice.sf64 = 8;
        p->prach_Partitioning = NEW(PRACH_Partitioning_t);
        p->prach_Partitioning->present = PRACH_Partitioning_PR_fdd;
        asc->accessServiceClass_FDD = NEW(AccessServiceClass_FDD_t);
        asc->accessServiceClass_FDD->availableSignatureStartIndex = 0;
        asc->accessServiceClass_FDD->availableSignatureEndIndex = 15;
        asc->accessServiceClass_FDD->assignedSubChannelNumber.buf = alloc(1);
        asc->accessServiceClass_FDD->assignedSubChannelNumber.buf[0] = 0xf0;
        asc->accessServiceClass_FDD->assignedSubChannelNumber.size = 1;
        asc->accessServiceClass_FDD->assignedSubChannelNumber.bits_unused = 4;
        ADD(&p->prach_Partitioning->choice.fdd.list, asc);
        p->ac_To_ASC_MappingTable = NEW(AC_To_ASC_MappingTable_t);
        for (i = 0; i < 7; ++i) ADD(&p->ac_To_ASC_MappingTable->list, NEW(AC_To_ASC_Mapping_t));
        p->modeSpecificInfo.choice.fdd.primaryCPICH_TX_Power = NEW(PrimaryCPICH_TX_Power_t);
        *p->modeSpecificInfo.choice.fdd.primaryCPICH_TX_Power = 30;
        p->modeSpecificInfo.choice.fdd.constantValue = NEW(ConstantValue_t);
        *p->modeSpecificInfo.choice.fdd.constantValue = -10;
        p->modeSpecificInfo.choice.fdd.prach_PowerOffset = NEW(PRACH_PowerOffset_t);
        p->modeSpecificInfo.choice.fdd.prach_PowerOffset->powerRampStep = 2;
        p->modeSpecificInfo.choice.fdd.prach_PowerOffset->preambleRetransMax = 8;
        p->modeSpecificInfo.choice.fdd.rach_TransmissionParameters = NEW(RACH_TransmissionParameters_t);
        p->modeSpecificInfo.choice.fdd.rach_TransmissionParameters->mmax = 4;
        p->modeSpecificInfo.choice.fdd.rach_TransmissionParameters->nb01Min = 0;
        p->modeSpecificInfo.choice.fdd.rach_TransmissionParameters->nb01Max = 10;
        p->modeSpecificInfo.choice.fdd.aich_Info = NEW(AICH_Info_t);
        p->modeSpecificInfo.choice.fdd.aich_Info->channelisationCode256 = 2;
        /* Two TFs on each channel: no TB and one TB, TFCIs 0 and 1. */
        ASN_STRUCT_FREE(asn_DEF_TransportFormatSet, p->rach_TransportFormatSet);
        p->rach_TransportFormatSet = NEW(TransportFormatSet_t);
        tfs(p->rach_TransportFormatSet, 2);
        ASN_STRUCT_FREE(asn_DEF_TFCS, p->rach_TFCS);
        p->rach_TFCS = tfcs(2);
        ASN_STRUCT_RESET(asn_DEF_TransportFormatSet,
            &d->fach_PCH_InformationList->list.array[0]->transportFormatSet);
        tfs(&d->fach_PCH_InformationList->list.array[0]->transportFormatSet, 2);
        tfs(&pch->transportFormatSet, 2);
        pch->transportChannelIdentity = 3;
        ADD(&d->fach_PCH_InformationList->list, pch);
        ASN_STRUCT_FREE(asn_DEF_TFCS, d->tfcs);
        d->tfcs = tfcs(8);
        d->pich_Info = NEW(PICH_Info_t);
        d->pich_Info->present = PICH_Info_PR_fdd;
        d->pich_Info->choice.fdd.channelisationCode256 = 4;
        d->pich_Info->choice.fdd.pi_CountPerFrame = PI_CountPerFrame_e18;
    }
    ADD(&s->prach_SystemInformationList.list, p);
    ADD(&s->sCCPCH_SystemInformationList.list, d);
    return s;
}

static void check(asn_TYPE_descriptor_t *td, void *v) {
    char error[512]; size_t n = sizeof(error);
    if (asn_check_constraints(td, v, error, &n)) {
        fprintf(stderr, "Invalid %s: %s\n", td->name, error); exit(1);
    }
}

int main(int argc, char **argv) {
    SysInfoType5_t *s;
    unsigned char buf[8192] = {0};
    asn_enc_rval_t enc;
    FILE *f;
    size_t n, i;
    if (argc == 3 && !strcmp(argv[1], "--decode")) {
        asn_dec_rval_t dec;
        s = NULL;
        f = fopen(argv[2], "rb"); if (!f) { perror(argv[2]); return 1; }
        n = fread(buf, 1, sizeof(buf), f); fclose(f);
        dec = uper_decode(NULL, &asn_DEF_SysInfoType5, (void **)&s, buf, n, 0, 0);
        fprintf(stderr, "decode_code=%d consumed_bits=%zu\n", dec.code, dec.consumed);
        if (dec.code != RC_OK) { ASN_STRUCT_FREE(asn_DEF_SysInfoType5, s); return 2; }
        check(&asn_DEF_SysInfoType5, s);
        xer_fprint(stdout, &asn_DEF_SysInfoType5, s);
        ASN_STRUCT_FREE(asn_DEF_SysInfoType5, s); return 0;
    }
    if (argc != 3 || atoi(argv[1]) < 0 || atoi(argv[1]) > 8) {
        fprintf(stderr, "Usage: %s CASE(0..8) OUTPUT.bin | --decode INPUT.bin\n", argv[0]); return 1;
    }
    s = fixture(atoi(argv[1]));
    check(&asn_DEF_SysInfoType5, s);
    enc = uper_encode_to_buffer(&asn_DEF_SysInfoType5, NULL, s, buf, sizeof(buf));
    if (enc.encoded < 0) { fprintf(stderr, "Encoding failed at %s\n", enc.failed_type->name); return 1; }
    n = ((size_t)enc.encoded + 7) / 8;
    f = fopen(argv[2], "wb"); if (!f) { perror(argv[2]); return 1; }
    if (fwrite(buf, 1, n, f) != n || fclose(f)) return 1;
    printf("{\"bits\":%ld,\"hex\":\"", (long)enc.encoded);
    for (i = 0; i < n; ++i) printf("%02x", buf[i]);
    puts("\"}");
    ASN_STRUCT_FREE(asn_DEF_SysInfoType5, s);
    return 0;
}
