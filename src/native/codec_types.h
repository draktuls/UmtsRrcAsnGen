#ifndef RRC_CODEC_TYPES_H
#define RRC_CODEC_TYPES_H

#include <string.h>
#include "SysInfoType5.h"
#include "TransportFormatSet.h"
#include "CommonDynamicTF-Info.h"
#include "CommonTransChTFS.h"
#include "NumberOfTransportBlocks.h"
#include "TFCS.h"
#include "BitModeRLC-SizeInfo.h"
#include "OctetModeRLC-SizeInfoType1.h"
#include "OctetModeRLC-SizeInfoType2.h"
#include "LogicalChannelList.h"
#include "generator_types.h"

static asn_TYPE_descriptor_t *rrc_descriptor(const char *name) {
    static asn_TYPE_descriptor_t *const types[] = {
        &asn_DEF_SysInfoType5, &asn_DEF_TransportFormatSet, &asn_DEF_CommonDynamicTF_Info,
        &asn_DEF_CommonTransChTFS, &asn_DEF_NumberOfTransportBlocks, &asn_DEF_TFCS,
        &asn_DEF_BitModeRLC_SizeInfo, &asn_DEF_OctetModeRLC_SizeInfoType1,
        &asn_DEF_OctetModeRLC_SizeInfoType2, &asn_DEF_LogicalChannelList,
        GENERATOR_TYPE_DESCRIPTORS};
    size_t i;
    for (i = 0; i < sizeof(types) / sizeof(types[0]); ++i)
        if (!strcmp(name, types[i]->name)) return types[i];
    return NULL;
}

#endif
