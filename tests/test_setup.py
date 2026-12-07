"""R3-only setup generation, historical wire compatibility and presence rules."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from asn1_value import ROOT, decode_value, encode_value, parse_value
from generator import main
from generator_pkg.channels import setup
from generator_pkg.downlink import assignment, unwrap_payload
from generator_pkg.profiles import Builder
from generator_pkg.setup import release_body


def later_setup(release):
    body = Builder('minimal').build('RRCConnectionSetup-' + release + '-IEs')[2]
    choice = (release, {'rrcConnectionSetup-' + release: body})
    for _ in range(int(release[1:]) - 4):
        choice = ('criticalExtensions', choice)
    return ('later-than-r3', {'initialUE-Identity': ('imsi', [0,0,1,0,1,0,1,2,3,4,5,6,7,8,9]),
            'rrc-TransactionIdentifier': 0, 'criticalExtensions': choice})


class SetupTests(unittest.TestCase):
    def source(self, profile='normal', duplex='fdd'):
        return assignment('RRCConnectionSetup', setup(profile, duplex)[2])

    def test_profiles_match_original_r99_and_have_initial_context(self):
        for duplex in ('fdd', 'tdd'):
            for profile in ('minimal', 'normal', 'extreme'):
                with self.subTest(duplex=duplex, profile=profile):
                    value = setup(profile, duplex)[2]
                    self.assertEqual(set(value[1]), {'rrcConnectionSetup-r3'})
                    body = value[1]['rrcConnectionSetup-r3']
                    self.assertNotIn('activationTime', body)
                    self.assertNotIn('capabilityUpdateRequirement', body)
                    self.assertEqual(body['new-c-RNTI'], (1,16))
                    self.assertEqual(body['rrc-TransactionIdentifier'], 0)
                    self.assertEqual(body['utran-DRX-CycleLengthCoeff'], 6)
                    self.assertEqual(len(body['srb-InformationSetupList']),4 if profile=='extreme' else 3)
                    data, meta = encode_value(assignment('RRCConnectionSetup',value),engine='compare')
                    self.assertTrue(meta['match'])
                    self.assertTrue(meta['rrc_release_audit']['reference_uper_match'])
                    self.assertEqual(meta['rrc_release_audit']['reference_bits'],meta['bits'])
                    if duplex=='fdd':
                        fdd=body['dl-CommonInformation']['dl-DPCH-InfoCommon']['modeSpecificInfo'][1]
                        self.assertNotIn('dl-rate-matching-restriction',fdd)
                        self.assertEqual(meta['rrc_setup_timing']['status'],'pass')

    def test_old_missing_offset_requires_repair(self):
        value=setup('normal','fdd')[2]
        value[1]['rrcConnectionSetup-r3']['dl-CommonInformation']['modeSpecificInfo'][1].pop('defaultDPCH-OffsetValue')
        text=assignment('RRCConnectionSetup',value)
        before,_=encode_value(text,engine='compare',_setup_validation=False)
        with self.assertRaisesRegex(ValueError,'timing is incomplete'):
            encode_value(text,engine='compare')
        after,meta=encode_value(text,engine='compare',dpch_offset_chips=0)
        self.assertNotEqual(before,after)
        self.assertTrue(meta['rrc_release_audit']['reference_uper_match'])

    def test_offset_units_and_frame_wrap(self):
        for chips in (0,512,2560,38400,38912,306688):
            data,meta=encode_value(self.source(),engine='compare',dpch_offset_chips=chips)
            _,obj=parse_value(decode_value(data,'RRCConnectionSetup'))
            body=release_body(obj.get_val())[1]
            self.assertEqual(body['dl-CommonInformation']['modeSpecificInfo'][1]['defaultDPCH-OffsetValue'],chips//512)
            self.assertEqual(body['dl-InformationPerRL-List'][0]['dl-DPCH-InfoPerRL'][1]['dpch-FrameOffset'],(chips%38400)//256)
            self.assertEqual(meta['rrc_setup_timing']['status'],'pass')
        for invalid in (-1,1,256,306689,307200,True,'bad'):
            with self.assertRaisesRegex(ValueError,'dpch-offset-chips'):
                encode_value(self.source(),dpch_offset_chips=invalid)

    def test_later_branches_and_r4_cell_id_are_blocked(self):
        for release in ('r4','r5','r7','r12'):
            text=assignment('RRCConnectionSetup',later_setup(release))
            raw,_=encode_value(text,engine='compare',_setup_validation=False)
            self.assertIn('later-than-r3',decode_value(raw,'RRCConnectionSetup'))
            with self.assertRaisesRegex(ValueError,'Release 3 only'):
                encode_value(text,engine='compare')
        with self.assertRaisesRegex(ValueError,'Release 3 only'):
            encode_value(self.source(),rrc_release='r5')
        with self.assertRaisesRegex(ValueError,'SIB3'):
            encode_value(self.source(),cell_identity=0x0012345)
        value=setup('normal','fdd')[2]
        value[1]['laterNonCriticalExtensions']={'v4b0NonCriticalExtensions':{
          'rrcConnectionSetup-v4b0ext':{'cell-id-PerRL-List':[(0x0012345,28)]}}}
        with self.assertRaisesRegex(ValueError,'laterNonCriticalExtensions'):
            encode_value(assignment('RRCConnectionSetup',value))

    def test_r99_forbidden_and_conditional_fields(self):
        value=setup('extreme','fdd')[2]
        common=value[1]['rrcConnectionSetup-r3']['dl-CommonInformation']['dl-DPCH-InfoCommon']['modeSpecificInfo'][1]
        common['dl-rate-matching-restriction']={'restrictedTrCH-InfoList':[{
          'dl-restrictedTrCh-Type':'dch','restrictedDL-TrCH-Identity':1,'allowedTFIList':[0,1]}]}
        with self.assertRaisesRegex(ValueError,'8.6.6.28'):
            encode_value(assignment('RRCConnectionSetup',value))
        value=setup('normal','fdd')[2]
        value[1]['rrcConnectionSetup-r3']['dl-InformationPerRL-List'][0]['dl-DPCH-InfoPerRL'][1]['closedLoopTimingAdjMode']='slot1'
        with self.assertRaisesRegex(ValueError,'conditional on transmit diversity'):
            encode_value(assignment('RRCConnectionSetup',value))

    def test_no_setup_integrity_protection(self):
        value={'integrityCheckInfo':{'messageAuthenticationCode':(0x12345678,32),'rrc-MessageSequenceNumber':0},
               'message':('rrcConnectionSetup',setup('normal','fdd')[2])}
        with self.assertRaisesRegex(ValueError,'shall not be integrity protected'):
            encode_value(assignment('DL-CCCH-Message',value))

    def test_cli_r3_raw_wrapped_and_channel_editing(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as tmp:
            folder=Path(tmp).resolve();self.assertTrue(folder.is_relative_to((ROOT/'build').resolve()))
            source=folder/'source.asn1';source.write_text(self.source())
            options=['--rrc-release','r3','--dpch-offset-chips','0','--imsi','001010123456789',
                     '--srnc-identity','1','--s-rnti','1','--c-rnti','1','--transaction-id','0']
            with contextlib.redirect_stdout(io.StringIO()):
                main(['ccch',str(source),*options,'--out-dir',str(folder/'ccch')])
                main(['encode',str(source),*options,'--out-dir',str(folder/'raw')])
                main(['add-srb',str(source),*options,'-o',str(folder/'edited.asn1')])
            wrapped=(folder/'ccch/DL-CCCH-Message.bin').read_bytes()
            self.assertEqual(unwrap_payload(wrapped,'ccch')[0],(folder/'raw/source.bin').read_bytes())
            _,obj=parse_value((folder/'edited.asn1').read_text())
            self.assertEqual(obj.get_val()[0],'r3')
            self.assertEqual(len(obj.get_val()[1]['rrcConnectionSetup-r3']['srb-InformationSetupList']),4)
            for opts in (['--rrc-release','r5'],['--cell-identity','0x12345']):
                with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                    main(['ccch',str(source),*opts,'--out-dir',str(folder/'bad')])
                self.assertFalse((folder/'bad').exists())


if __name__=='__main__':unittest.main()
