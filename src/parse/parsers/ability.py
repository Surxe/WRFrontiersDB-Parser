# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from parse.parsers.module_tag import ModuleTag
from parsers.object import ParseObject
from utils import logger, ParseTarget, ParseAction, process_key_to_parser_function, asset_to_asset_path, asset_to_data, asset_path_to_data, parse_colon_colon, parse_curve, path_to_file_name, merge_dicts
from parsers.image import parse_image_asset_path
from parsers.localization_table import parse_localization

class Ability(ParseObject):
    objects = dict()  # Dictionary to hold all Class instances

    def _parse(self):
        if 'ClassDefaultObject' in self.source_data:
            data = asset_to_data(self.source_data["ClassDefaultObject"])
        else:
            data = self.source_data
        # Wrapper for main ability parsing
        overlayed_data = self._parse_from_data(data)
        for key, value in overlayed_data.items():
            setattr(self, key, value)

        # Locate WeaponInfos under the misc attribute and move it to the weapon_char_module_ref attribute
        if hasattr(self, 'misc') and 'spawn_actor_action' in self.misc and 'ActorClass' in self.misc['spawn_actor_action'] and 'WeaponInfos' in self.misc['spawn_actor_action']['ActorClass']:
            self.weapon_char_module_ref = self.misc['spawn_actor_action']['ActorClass'].pop('WeaponInfos')
            # Drop the containers the pop may have emptied
            if not self.misc['spawn_actor_action']['ActorClass']:
                del self.misc['spawn_actor_action']['ActorClass']
            if not self.misc['spawn_actor_action']:
                del self.misc['spawn_actor_action']

    def _parse_from_data(self, source_data: dict):
        props = source_data.get("Properties")

        template_ability_data = None
        if 'Template' in source_data:
            template_ability_data = self._parse_and_merge_template(source_data["Template"])

        if not props:
            return template_ability_data

        key_to_parser_function = {
            "MaxThreadDistance": "value",
            "DamageAreaClass": self._p_actor_class,
            "DamageAreaRelativeLocation": "value",
            "DamageAreaRadius": "value",
            "DamageAreaHalfHeight": "value",
            "PlacementType": parse_colon_colon,
            "StrikesPerTarget": "value",
            "StrikeScatterRadius": "value",
            "TimeBetweenStrikesInTarget": "value",
            "ScannedBuffClass": (self._p_actor_class, "scanned"),
            "VulnerabilityBuffClass": (self._p_actor_class, "vulnerability"),
            "HuntersMarkBuffClass": (self._p_actor_class, "hunters_mark"),
            "AssociatedActions": None, #dupe data
            "UberGraphFrame": None,
            "ExplodeCount": "value",
            "ImpactPointsCount": "value",
            "ThinBeamTime": "value",
            "ThickBeamTime": "value",
            "Damage": parse_curve,
            "ActorMeshFXClass": None,
            "ActorClass": self._p_actor_class,
            "bStandaloneActor": "value",
            "DestroyWithOwner": "value",
            "TargetingType": {"parser": parse_colon_colon, "action": ParseAction.DICT_ENTRY, "target_dict_path": "targeting", "target": ParseTarget.MATCH_KEY},
            "TargetingStartedSoundEvent": None,
            "TargetingEndedSoundEvent": None,
            #"TargetingMarkerClass": {'parser': self._p_confirmation_action, 'target': 'targeting'},
            "Struct Ref": None, # values in this dict are nonsense, but the keys are what I'd expect to be important, though should be referenced elsewhere with actual values. steel feathers dmg
            "SocketName": None,
            "SystemTemplate": None,
            "ReactionOnRecharge": None, #voice line
            "SpawnActorAction": {"parser": self._p_spawn_action, "action": ParseAction.DICT_ENTRY, "target": ParseTarget.MATCH_KEY_SNAKE},
            "ConfirmationAction": {"parser": self._p_confirmation_action, "action": ParseAction.DICT_ENTRY, "target_dict_path": "targeting", "target": ParseTarget.MATCH_KEY},
            "HackingCastAction": {"parser": self._p_hacking_cast_action, "action": ParseAction.DICT_ENTRY, "target_dict_path": "targeting", "target": ParseTarget.MATCH_KEY},
            "ActorCDOShapeComponent": self._p_actor_class,
            "TargetingActionWithConfirmation": {"parser": self._p_confirmation_action, "action": ParseAction.DICT_ENTRY, "target_dict_path": "targeting", "target": ParseTarget.MATCH_KEY},
            "ImmediateTargetingAction": None,
            "SPawnAction": None, #typo on their end
            "ProjectileTypes": {"parser": self._p_projectile_types, "action": ParseAction.ATTRIBUTE, "target": ParseTarget.MATCH_KEY_SNAKE},
            # FlamingRider napalm mechanic
            "NapalmProjectileTypes": self._p_projectile_types,
            "NapalmSpawnAction": self._p_napalm_spawn_action, # unique data: TimeBetweenShots, bIsBallisticProjectile
            "NapalmAreaLifeSpan": "value",
            "NapalmTargetSideDeviation": "value",
            "NapalmTargetBackwardDistance": "value",
            # ShadowStrike arrival
            "ArrivalDamageRadius": "value",
            "ArrivalFX": None, #vfx
            "DestinationMarkerClass": None, #targeting marker UI
            "DestinationMarkerAction": None, #targeting marker UI (size == ArrivalDamageRadius)
            # Nitro (Helios chassis) movement multipliers
            "MaxSpeedMultiplier": "value",
            "MaxAccelerationMultiplier": "value",
            "RotationRateYawMultiplier": "value",
            "MeshFXClass": None, #mesh fx
            "AIConditionOperator": {"parser": parse_colon_colon, "action": ParseAction.DICT_ENTRY, "target_dict_path": "ai", "target": "condition_operator"},
            "AIConditions": {"parser": self._p_ai_conditions, "action": ParseAction.DICT_ENTRY, "target_dict_path": "ai", "target": "conditions"},
            "ActivationChargePoints": "value",
            "Name": {"parser": parse_localization, "action": ParseAction.ATTRIBUTE, "target": ParseTarget.MATCH_KEY_SNAKE},
            "Description": {"parser": parse_localization, "action": ParseAction.ATTRIBUTE, "target": ParseTarget.MATCH_KEY_SNAKE},
            "PrimaryParameter": "value",
            "SecondaryParameter": "value",
            "Cooldown": {"parser": "value", "action": ParseAction.DICT_ENTRY, "target_dict_path": "cooldown", "target": ParseTarget.MATCH_KEY},
            "CooldownPolicy": {"parser": parse_colon_colon, "action": ParseAction.DICT_ENTRY, "target_dict_path": "cooldown", "target": ParseTarget.MATCH_KEY},
            "CastDuration": "value",
            "BattleHUDWidgetClass": None, #is a generic widget class, looks like nothing useful
            "EffectType": self._p_effect_type,
            "bDeactivateIfOwnerDie": "value",
            "Icon": {"parser": parse_image_asset_path, "action": ParseAction.ATTRIBUTE, "target": "icon_path"},
            "CameraFX": None,
            "DurationParamName": None, #no clue but its "None", only used by steel feathers
            "ActivationReaction": None, #voiceline, like ActivationSoundEvent, maybe for "victim" though? used by tyr heal drone
            "CastStartedSoundEvent": None,
            "ActivationSoundEvent": None,
            "DeactivationSoundEvent": None,
            "CooldownChannel": None,
            "CooldownSpeedChannel": None,
            "GenericAbilityChannel": None,
            "PrimaryParameterChannel": None,
            "SecondaryParameterChannel": None,
            "InitialDurationChannel": None,
            "StatusFXManager": None,
            "InitialDuration": "value",
            "AttachSocketName": None,
            "ActiveStateBuffs": self._p_actor_class,
            "PrimaryStatMetaInformation": None, #already included in Module
            "SecondaryStatMetaInformation": None, #already included in Module. Supply Surge for example in ability file says primary is Duration, secondary is SpeedBoost. In DA module file, primary is Duration, secondary is *ActEfficiency(correct)*
            "bHasIndefiniteDuration": "value",
            "AbilityScaler": None, # interestingly, contains blank information. ability scalers are specified in the original module file
            "IsHidden": "value",
            "InitialCooldown": None, #often 0
            "bMovementAbility": None,
            "MaxCharges": None, # says blackout has 1 charge but it doesnt
            "RampUpDuration": "value",
            "ReactionToShooting": parse_colon_colon,
            "DeactivationReaction": None, #FX of swarm
            "DeactivationTargetSoundEvent": None,
            "DeactivationOtherSoundEvent": None,
            "ActivationOtherSoundEvent": None,
            "ActivationTargetSoundEvent": None,
            "TensionLinkBeamFX": None,
            "AuraFX": None,
            "TrailFX": None,
            "ColorIdParam": None,
            "WeaponFX": None,
            "StartCastAnimation": None,
            "CastMeshFX": None,
            "OvertipFX": None,
            "OvertipFXDestroyPolicy": None,
            "BeamDistanceRTPC": None,
            "StealthAfterFireRestoreTimeout": "value",
            "TeleportingSoundEvent": None,
            "EndOfLifetimeSoundEvent": None,
            "BeaconClass": None,
            "MeshFX": None,
            "TeleportFX": None,
            "StartCastFX": None,
            "DamageDecalClass": None,
            "FieldRadius": "value", # matriarch
            "CloneSpawnLocationOffset": "value",
            "AIControllerClass": None,
            "BotBuffClass": None,
            "CloneBuffClass": None,
            "CopyToCloneBuffs": None,
            "BotDeathFX": None,
            "BotDeathSoundEvent": None,
            "CancellationCooldown": "value",
            "StackingBuffClass": self._p_actor_class,
            "MaxStacks": "value",
            "MaxTargetingDistance": {"parser": "value", "action": ParseAction.DICT_ENTRY, "target_dict_path": "targeting", "target": ParseTarget.MATCH_KEY}, #lancelot, despite it not having any targeting and iirc radius specified elsewhere
            "Mobility Modifier": "value",  # grim snare
            "Max Speed Modifier": "value",  
            "PreferredInputAction": None, #cyclops targeting, too complex to bother
            "TransfusionRaySoundEvent": None,
            "Radius": "value",
            "TransfusionInterval": "value", #bullwark
            "TransfusionThreshold": "value", #bullwark, unknown meaning
            "TransfusionSourceFx": None,
            "TransfusionSphereFx": None,
            "TransfusionRayFx": None,
            "LaunchSoundEvent": None, #bulgasari
            "TimeBetweenLaunch": "value", #bulgasari
            "LaunchCount": "value", #bulgasari
            "DamageAreaDecalClass": None,
            "LaunchFX": None,
            "LaunchLocation": "value",
            "LaunchRotation": "value",
            "FlyTime": "value", #unknown usage for bulgasari
            "MaxSpawnDistance": "value",
            "bLockOnActor": {"parser": "value", "action": ParseAction.DICT_ENTRY, "target_dict_path": "targeting", "target": ParseTarget.MATCH_KEY},
            "TargetingMarkerClass": None,
            "AssistanceRadius": None,
            "RetributionAnimTime": None,
            "WeaponInfos": {"parser": self._p_weapon_infos, "action": ParseAction.ATTRIBUTE, "target": "weapon_char_module_ref"}, # ares retribution and volta tesla coil
            "ActivateWeaponsAction": {"parser": self._p_activate_weapons_action, "action": ParseAction.ATTRIBUTE, "target": "weapon_char_module_ref"},
            "TurnSpeed": None, #homign pack
            "CruiseHeightRange": None,
            "CruiseRollSeconds": None,
            "CruiseRollSeconds": None,
            "HomingClimbSpeed": None,
            "HomingClimbAcceleration": None,
            "HomingCruiseAcceleration": None,
            "HomingClimbTurnRate": None,
            "HomingCruiseTurnRate": None,
            "CruiseHeightMin": None,
            "RandomizeCruiseRoll": None, #homing pack end
            "AreaRadius": "value",
            "ActiveRadius": "value",
            "PrimaryTargetVFX": None,
            "SecondaryTargetVFX": None,
            "TargetHitSFX": None,
            "PrimaryTargetImpactVFX": None,
            "VoiceoverOnHit": None,
            "VoiceoverOnHit_Victim": None,
            "SpawnLocationOffset": "value",  # umbrella
            "bCheckMinSpawnHeight": None,
            "MinSpawnHeight": "value",  # umbrella
            "ActiveStatFX": None,
            "CastReaction": None, #voiceline
            "TrajectoryHint": None,
            "ActiveStateFX": None,
            "DeathSequencesContainer": None, #loki
            "bCanBeCanceledWhileActive": "value",
            "CastEndedSoundEvent": None,
            "IsCasting": "value", #indicates channel i would guess
            "Area Radius": "value",
            "BuffOnHit": self._p_actor_class,  # this is used by bulgasari, but the buff is not defined in the game files, so not sure what it does
            "ExplosionSettings": None, #impact vfx
            "DamageFactor": "value",
            "DamageRedirectSoundEvent": None,
            "DamageReceiveSoundEvent": None,
            "DamageRedirectVisuals": None,
            "ShieldVisuals": None,
            "bStartWithMaxCharges": "value", #false for counterattack, odd, its cycle gear, so none have charges
            "ChargeTrigger": self._p_charge_trigger,
            "Spread": "value",
            "LaunchHeight": "value",
            "SingulatorsCount": "value",
            "SpawnSocketNames": None, #matriarch singulators
            "SweepObjectTypes": None,
            "Swipe Impulse Magnitude": "value",  # grim scythe
            "On Collision Buff Duration": "value",
            "On Collision AoE Damage": parse_curve,
            "SweepRadius": "value",
            "Explosion Impulse Magnitude": "value",
            "Explosion Radius": "value",
            "Teleport Trace System": None,
            "Explosion Vertical Angle": "value",
            "Swipe Vertical Angle": "value",
            "TeleportAction": None,
            "TeleportDistance": "value",
            "Actions": self._p_actions,
            "bAllowStatsReporting": "value", #i.e dash does not have stats reporting, defaulted to true
            "EndCastFX": None,
            "DamageBuff": self._p_actor_class, # gamma beam
            "TargetPosParam": None,
            "ShowRayParam": None,
            "FadeOutParam": None,
            "CharacterAttitudeRTPC": None,
            "DamageDistanceMin": "value", #does gamma beam really deal 0 dmg in 50m or less?
            "DamageDistanceMax": "value",
            "BuffOnEnemyClass": self._p_actor_class, # recon
            "MaxSpeedModifier": self._p_max_speed_modifier,
            "MaxAccelerationModifier": self._p_max_speed_modifier,
            "CollisionBoxExtent": "value",
            "ImpulsePower": "value",
            "VerticalImpulsePowerRatio": "value",
            "MinVerticalImpulsePower": "value",
            "DistanceBetweenMines": "value", #minefield
            "MineFieldCount": "value",
            "ActivationFuelCost": "value", #grim l shoulder
            "bUseOwnerCollisionProfile": "value",
            "CustomCollisionProfile": None,
            "TargetBuff": self._p_actor_class,  # fuel burn
            "JumpFuelCost": "value", #jump jet (flying)
            "FuelCostToStartAirborne": "value",
            "JumpTime": "value",
            "JumpPreparingSoundEvent": None,
            "JumpSoundEvent": None,
            "FlyStartedSoundEvent": None,
            "FlyFinishedSoundEvent": None,
            "JetpackMaxVerticalSpeed": "value",
            "bOverrideAirControl": "value",
            "AirControl": "value",
            "JetpackStartVerticalImpulse": "value",
            "JetpackJumpAccelerationForce": "value",
            "ResourceUnitsPerSecond": {"parser": "value", "action": ParseAction.DICT_ENTRY, "target_dict_path": "resource", "target": ParseTarget.MATCH_KEY_SNAKE}, #fuel reserve
            "ResourceType": {"parser": "value", "action": ParseAction.DICT_ENTRY, "target_dict_path": "resource", "target": ParseTarget.MATCH_KEY_SNAKE},
            "CameraShakeOnDamage": None, # flashbang
            "SpawnActorCollisionHandlingMethod": None, #varangian
            "Height": "value",
            "MaxRegeneratedUnits": "value", #fuel reserve
            "RestrictActivationWhileAirborne": "value",
            "WeaponNiagaraFX": None, #instant reload
            "UsageFuelCost": "value", #alpha chassis dash
            "FuelConsumptionDuration": "value",
            "MinimumDuration": "value",
            "LevitationHeight": "value", #anansi legs
            "AccelerationForce": "value",
            "MaxVelocityHorizontal": "value",
            "DragCoefficientX": "value",
            "DragCoefficientY": "value",
            "FuelUsagePerSecond": "value",
            "MinFuelRequired": "value",
            "SpawnRelativeLocation": "value", #old camo web
            "VerticalAccelerationForceCurve": self._p_vertical_accel_curve,
            "AirControlBoostMultiplier": "value",
            "AirControlBoostVelocityThreshold": "value",
            "JumpMovementMode": parse_colon_colon,
            "GroundAction": None, #anansi chassis, too complex to bother
            "InAirAction": None, #same
            "InAirJumpFuelCostPenaltyByNum": "value",
            "AfterJumpFuelRegenerationDelay": "value",
            "DelayBetweenActions": "value",
            "ActivationFuelCost": "value", #blink
            "TargetingAction": self._p_targeting_action,
            "FriendlyEffectMaterial": None,
            "HostileEffectMaterial": None,
            "TransitionTime": "value",
            "InputActionOccupationPriority": None, #orbital strike
            "CompensationPower": "value", #kumo chassis
            "BuffAreaDistance": "value", #kumo torso
            "DistanceRange": self._p_distance_range,
            "BuffOnTarget": self._p_actor_class,
            "MuzzleGrapplingTailEffect": None, #vfx
            "GrapplingTailEffect": None,
            "ImpactGrappingTailEffect": None,
            "MuzzleSocketName": None,
            "GrapplingSocketName": None,
            "DirectDamage": "value", #crix, 50k, doesnt seem to be used though
            "PullingAction": self._p_pulling_action,
            "ImpactGrapplingTailEffect": None, #vfx
            "SpawnSoundEvent": None,
            "InputMappingContext": None, #typhon, idk what means
            "ProjectileActivationType": parse_colon_colon,
            "ConeRadius": "value",
            "ConeHalfAngleInDegrees": "value",
            "BuffToOwner": p_actor_class,
            "BuffToTeammate": p_actor_class,
            "bSyncOwnerKickbackFromProjectileAndScaler": "value",
            "DamageResistance": "value", #paladin's ward
            "VisibilityConeHalfAngle": "value", #tesla feed, line of sight to the marked ally
            "bIsPassive": "value", #cerberus gatekeeper frame
            # Death From Above (Mercury torso)
            "PushingAction": self._p_pushing_action, #leap impulse
            "LandingDamage": parse_curve,
            "PushingSettings": p_pushing_settings, #knockback on landing
            "DistToPushImpulse": parse_curve,
            "BlockedAbilities": self._p_blocked_abilities,
            "TimeTakeoffTrackingRestriction": "value", #exact meaning unconfirmed, likely seconds
            "PushingCameraShake": self._p_pushing_camera_shake,
            "Attach Point Name": None, #vfx attach sockets
            "LandingFXes": None, #impact vfx/sfx
        }

        my_ability_data = self._process_key_to_parser_function(
            key_to_parser_function, props, set_attrs=False, default_configuration={
                'action': ParseAction.DICT_ENTRY,
                'target_dict_path': 'misc',
                'target': ParseTarget.MATCH_KEY
            })

        overlayed_data = merge_dicts(template_ability_data, my_ability_data)

        return overlayed_data
    
    def _p_pulling_action(self, data: dict):
        logger.debug(f"Parsing pulling action for {self.id}")

        data = asset_to_data(data)
        if 'Template' in data:
            template_data = self._p_pulling_action(data["Template"])
        else:
            template_data = {}

        if 'Properties' not in data:
            my_data = {}
        else:
            key_to_parser_function = {
                "PulledActor": parse_colon_colon,
                "DistanceRange": lambda x: x['max'],
                "PullingEntryDuration": "value",
                "PullingEntryBlendExponent": "value",
                "ForceRange": "value",
                "PullingForceEasingFunction": None,
                "PullingEntryEasingFunction": None,
                "PullingFx": None,
            }

            my_data = self._process_key_to_parser_function(
                key_to_parser_function, data["Properties"], log_descriptor="PullingAction", set_attrs=False, default_configuration={
                    'target': ParseTarget.MATCH_KEY
                }
            )

        return merge_dicts(template_data, my_data)

    def _p_pushing_action(self, data: dict):
        # The Template's own data is merged in with the ability's template
        props = asset_to_data(data).get("Properties")
        if not props:
            return

        key_to_parser_function = {
            "PushingSettings": p_pushing_settings,
            "ExplosionSettings": None, #impact vfx
            "FxRadius": None, #vfx
        }
        return self._process_key_to_parser_function(
            key_to_parser_function, props, log_descriptor="PushingAction", set_attrs=False, default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )

    def _p_blocked_abilities(self, data: list):
        """
        The ability classes that cannot be used during this ability, as class id + name.
        Deliberately not Ability refs: they are generic classes (every chassis publishes its own
        instance of the dash / jump jet), so a ref would publish a near-duplicate Ability.
        """
        blocked = []
        for ability_class in data:
            default_object = asset_to_data(asset_to_data(ability_class)["ClassDefaultObject"])
            blocked.append({
                "class_id": path_to_file_name(asset_to_asset_path(ability_class)),
                "name": parse_localization(default_object["Properties"]["Name"]),
            })
        return blocked

    def _p_pushing_camera_shake(self, data: dict):
        key_to_parser_function = {
            "CameraShake1P": p_camera_shake,
            "CameraShake3P": p_camera_shake,
        }
        return self._process_key_to_parser_function(
            key_to_parser_function, data, log_descriptor="PushingCameraShake", set_attrs=False, default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )

    def _p_vertical_accel_curve(self, data: dict):
        data = asset_to_data(data)["Properties"]
        return parse_curve(data)

    def _p_distance_range(self, data: dict):
        key_to_parser_function_map = {
            "max": "value",
        }
        return self._process_key_to_parser_function(
            key_to_parser_function_map, data, log_descriptor="DistanceRange", set_attrs=False, default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )

    def _p_hacking_cast_action(self, data: dict):
        data = asset_to_data(data)

        parsed_data = {}
        if 'Properties' in data:
            key_to_parser_function = {
                "MaxRange": "value",
                "HackingFx": None,
                "TargetPosParam": None,
                "HackingFailedParam": None,
                "HackingTimeParam": None,
                "TargetCameraFX": None,
                "GetHackingTarget": None,
            }

            parsed_data = self._process_key_to_parser_function(
                key_to_parser_function, data["Properties"], log_descriptor="HackingCastAction", set_attrs=False, default_configuration={
                    'target': ParseTarget.MATCH_KEY
                }
            )

        if 'Template' in data:
            parsed_template_data = self._p_hacking_cast_action(data["Template"])
            parsed_data = merge_dicts(parsed_template_data, parsed_data)

        return parsed_data

    def _p_effect_type(self, data: str):
        etype = parse_colon_colon(data)
        # Return the effect type if it cant be casted to an int
        if not etype.isdigit():
            return etype
        #EffectType can be Defensive, Attack, or numerical code like 16
    
    def _p_activate_weapons_action(self, data: dict):
        data = asset_to_data(data)
        if data is None or data == [] or 'Properties' not in data:
            return
        return self._p_weapon_infos(data["Properties"]["WeaponInfos"])

    def _p_spawn_action(self, data: dict):
        logger.debug(f"Parsing spawn action for {self.id}")

        spawn_action_data = asset_to_data(data)

        if 'Properties' not in spawn_action_data:
            return

        key_to_parser_function = {
            "LaunchFXSocket": None, #vfx
            "TimeBetweenLaunch": "value",
            "FlyTime": "value",
            "FxLaunchLocation": None,
            "FxLaunchRotation": None,
            "LaunchFX": None,
            "LaunchAkEvent": None,
            "bDestroyActorOnExit": "value",
            "ActorClass": self._p_actor_class,
            "bAttachedActor": None,
            "AttachSocketName": None,
            "RelativeLocation": "value", #angler tesla feed drone spawns 1000 above the attach socket
            "OnActorSpawning": None, #matriarch shoulder L
            "LaunchFXColorIdParam": None,
        }

        parsed_spawn_data = self._process_key_to_parser_function(
            key_to_parser_function, spawn_action_data["Properties"], log_descriptor="SpawnAction", set_attrs=False, default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )

        return parsed_spawn_data

    def _p_napalm_spawn_action(self, data: dict):
        logger.debug(f"Parsing napalm spawn action for {self.id}")

        spawn_action_data = asset_to_data(data)

        if spawn_action_data is None or 'Properties' not in spawn_action_data:
            return

        key_to_parser_function = {
            "TimeBetweenShots": "value",
            "bIsBallisticProjectile": "value",
            "ProjectileTypes": self._p_projectile_types,
            "OnProjectileSpawning": None, # empty event delegate
        }

        return self._process_key_to_parser_function(
            key_to_parser_function, spawn_action_data["Properties"], log_descriptor="NapalmSpawnAction", set_attrs=False, default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )

    def _p_targeting_action(self, data: dict):
        logger.debug(f"Parsing targeting action for {self.id}")
        targeting_action_data = asset_to_data(data)

        if targeting_action_data is None or targeting_action_data == [] or 'Properties' not in targeting_action_data:
            return

        key_to_parser_function = {
            "FirstLocationOffset": "value",
            "DistanceBetweenTargets": "value",
            "NumTargets": "value",
            "MaxTargetingDistance": "value",
            "bIgnoreTypeOfTeamAttitude": "value",
            "TypeOfTeamAttitude": lambda list: [parse_colon_colon(item) for item in list], # think this means it can pass through actors that are allies
            "bCanBePlacedOnWalls": "value",
            "bRotateByNormal": None, # cannot discern how this works / what it means. rotate by normal curve? rotate what? this is used by Grim Snare
            "TunnelTraceHeight": None, # cannot discern how this works
            "bLockOnActor": "value",
            "AssistanceRadius": None, # cannot discern how this works
            "ConeRadius": "value",
            "ConeHalfAngleInDegrees": "value",
            "MaxTargetNum": "value",
            "ActorsType": "value", #angler tesla feed, raw int (1) - likely which actors can be targeted; no enum name in the export
            "TargetingMarkerAction": None,
            "TargetingStartedSoundEvent": None,
            "TargetingEndedSoundEvent": None,
            "bUnmarkTargetsOnExit": "value",
            "bMarkTargets": "value",
            "bLimitTargetingAngle": "value", #mercury death from above
            "MaxTargetingAngle": "value",
        }

        parsed_targeting_data = self._process_key_to_parser_function(
            key_to_parser_function, targeting_action_data["Properties"], log_descriptor="ConfirmationAction", set_attrs=False,
            default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )

        return parsed_targeting_data

    def _p_confirmation_action(self, data: dict):
        logger.debug(f"Parsing confirmation action for {self.id}")

        targeting_action_data = asset_to_data(data)
        return self._p_targeting_action(targeting_action_data["Properties"]["TargetingAction"])

        

    def _p_projectile_types(self, data: dict):
        logger.debug(f"Parsing projectile types for {self.id}")

        parsed_projectile_types = []
        for projectile_type in data:
            projectile_class_data = asset_to_data(projectile_type["ProjectileClass"])
            props = asset_to_data(projectile_class_data["ClassDefaultObject"])["Properties"]

            key_to_parser_function = {
                "UberGraphFrame": None,
                "ColorIdParam": None,
                "DelayTime": "value",
                "SocketNames": None,
                "RocketExplosionDebuffClass": self._p_actor_class,
                "ActorClass": self._p_actor_class,
                "AttachSocketName": None,
                "ActiveStateBuffs": self._p_actor_class,
                "AxisSocketName": None,
                "BuffActorClass": self._p_actor_class,
                "CollisionComponent": None,
                "MovementComponent": self._p_movement_component,
                "BuffsOnHit": self._p_actor_class,
                "DirectDamage": "value",
                "AoeDamage": parse_curve,
                "VisualDamage": None,
                "ExplosionSettings": None, #doesn't mention radius, looks too niche/complex to bother with
                "OnComponentExploded": None, #references the same props, oddly
                "CorpseTime": "value",
                "CorpseVisible": "value", #unsure what this and corpse time refer to. This is used only by napalm, so I would have guessed its napalm area duration, but there's a buff for the napalm area that is 5s which is what I feel like it is in game. CorpseTime is 3s here. worth checking in game if its 3s or 5s #TODO
                "NapalmDamagePerSecond": "value",
                "DistanceBetweenRockets": "value", # generic projectile scalar (0 for napalm)
                "CollisionProfileName": "value",
                "ExpansionDistanceSettingsDefault": (self._p_distance, "ExpansionDistanceSettings"),
                "EffectiveDistanceSettingsDefault": (self._p_distance, "EffectiveDistanceSettings"),
                "MaxDistanceSettingsDefault": (self._p_distance, "MaxDistanceSettings"),
                "DeathDistanceSettingsDefault": (self._p_distance, "DeathDistanceSettings"),
                "MinDistanceSettingsDefault": (p_this_distance_setting, "MinDistanceSettings"), #heat seeker, has only DirectDamageMultiplier (no Distance)
                "DefaultDistanceSettings": (parse_curve, "DefaultDistanceSettings"),
                "OwnerReactionOnHit": None, # voiceline
                "VictimReactionOnHoming": None,
                "VictimReactionOnHit": None, # voiceline
                "MeshComponent": None,
                "NumberOfMulticomponent": None,
                "TitanChargePerHit": "value",
                "TracerFX": None,
                "bUseTracerOnEachComponent": "value",
                "ImportedDistanceSettings": "value",
                "AliveComponentsMaskParam": None,
                "CoordsParam": None,
                "DirectionParam": None,
                "InitialLifeSpan": None, # this is 0s for napalm ability, so can't be correct i think
                "WhizBySettings": None,
                "bAlwaysRelevant": None, #no clue what this means
                "InitialLifeSpan": "value",
                "CanBeTransfused": ("value", "CanBeTransferred"), # fairly positive this is referring to loki decoy transferring statuses
                "AllyHealRatio": "value", #fraction of ally's max armor restored on hit (e.g. Tyr repairing shot)
                "SelfHealRatio": "value", #fraction of heal amount returned to self (e.g. Tyr repairing shot)
                "ReturnDelay": "value", #delay (s) before return heal applies (e.g. Tyr repairing shot)
                "RootComponent": None,
                "Stream": None,
                "DamgeZoneMultiplyer": "value", #blast wave
                "BlinkedEffect": None, #fx
                "FriendColor": None,
                "CurrentColor": None,
                "HostileColor": None,
                "StartOfDelaySoundEvent": None,
                "StopOfDelaySoundEvent": None,
                "PushingType": None, #also a numerical code
                "PushingSettings": p_pushing_settings,
                "bPassThroughShields": "value", #magnetic sensor
                "bCanBeDamaged": "value",
                "bSetVFXSizeFromCollision": None, #repulsor
                "ObstaclesCollisionComponent": None,
                "bUseGravityChangeFromDistanceCurve": "value", #ghost turret
                "GravityChangeFromDistance": parse_curve,
                "ContinuousPushing": None, #kinetic pulse, is empty
                "PushingEffect": None, #NSI - vfx?
                "AvoidMarker": None,
                "ContinuousPushingSettings": self._p_cont_pushing_settings,
                "TracerOffsetTime": None,
                "AscentTime": "value", #heat seeker, climb time before homing
                "bShowIncomingMissilesWarning": "value", #as for weapons (character_module.py)
            }

            parsed_proj = self._process_key_to_parser_function(
                key_to_parser_function, props, log_descriptor="ProjectileType", set_attrs=False, default_configuration={
                    'target': ParseTarget.MATCH_KEY
                })
            parsed_proj["SpawnSocketName"] = projectile_type["SpawnSocketName"]
            parsed_projectile_types.append(parsed_proj)

        return parsed_projectile_types
    
    def _p_cont_pushing_settings(self, data: dict):
        key_to_parser_function = {
            "Interval": "value",
            "PushingSettings": p_pushing_settings,
        }
        return self._process_key_to_parser_function(
            key_to_parser_function, data, log_descriptor="ContinuousPushingSettings", set_attrs=False, default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )
    
    def _p_actions(self, list: dict):
        """Dash actions (SDashAction), each merged over its archetype.

        A chassis Blueprint's SAction_N stores only the fields it changes; its Template is
        BP_Ability_DashDefault's SAction_N, which holds the rest. An action with no Template
        (a chassis's own extra action) or a field no Template sets is at the C++ default,
        which is 0 / false for every SDashAction field, so it is left out. An action that
        changes nothing is still listed, so indices keep matching the game's.
        """
        return [self._p_action(elem) for elem in list]

    def _p_action(self, data: dict):
        data = asset_to_data(data)
        template_data = self._p_action(data["Template"]) if 'Template' in data else {}
        if 'Properties' not in data:
            return template_data
        action_data = data["Properties"]

        key_to_parser_function = {
            "StartDelay": "value",
            "CanStartOnGround": "value",
            "CanStartMidair": "value",
            "bHasDuration": "value",
            "Duration": "value",
            "MaxSpeedModifier": self._p_max_speed_modifier,
            "bPlayVisualFX": None,
            "StartImpulse": "value",
            "bHasVelocityThreshold": "value",
            "VelocityThreshold": "value",
            "VerticalAcceleration": "value",
            "RequestedDirectionAcceleration": "value",
            "MinSpeedToStartAction": "value", #alpha chassis dash
            "bBlocksAirControl": "value",
        }

        parsed_action = self._process_key_to_parser_function(
            key_to_parser_function, action_data, log_descriptor="Action", set_attrs=False, default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )

        return merge_dicts(template_data, parsed_action)

    def _p_max_speed_modifier(self, data: dict):
        """SSimpleFloatChannelModifier, merged over its archetype like the action that holds it."""
        data = asset_to_data(data)
        template_data = self._p_max_speed_modifier(data["Template"]) if 'Template' in data else {}
        if "Properties" not in data:
            return template_data
        parsed_data = dict()
        if "Value" in data["Properties"]:
            parsed_data["Value"] = data["Properties"]["Value"]
        if "Type" in data["Properties"]:
            parsed_data["Type"] = parse_colon_colon(data["Properties"]["Type"])
        return merge_dicts(template_data, parsed_data)


    def _p_ai_condition(self, data: dict) -> dict:
        """Recursively parse and overlay AI condition and its template."""
        condition_data = asset_to_data(data)
        if not condition_data:
            return {}
        # Recursively parse template if present
        if "Template" in condition_data:
            base = self._p_ai_condition(condition_data["Template"])
        else:
            base = {}
        props = condition_data.get("Properties", {})
        result = dict(base)
        result.update(props)
        return result

    def _p_ai_conditions(self, data: dict):
        parsed_conditions = []
        for elem in data:
            if elem is None:
                continue
            parsed_ai_condition = self._p_ai_condition(elem)
            if parsed_ai_condition:
                parsed_conditions.append(parsed_ai_condition)
        if not parsed_conditions:
            return
        return parsed_conditions
        
    def _p_charge_trigger(self, data: dict):
        if data is None or data == []:
            return
        data = asset_to_data(data)
        if 'Properties' not in data:
            return
        return data["Properties"]
    
    def _p_actor_class(self, data):
        return p_actor_class(data)
    
    def _p_movement_component(self, data):
        return p_movement_component(data)
    
    def _p_weapon_infos(self, data: dict):
        logger.debug(f"Parsing weapon infos for {self.id}")
        return p_weapon_infos(data)
    
    def _p_distance(self, data):
        return data["Distance"]

def p_this_distance_setting(data):
    key_to_parser_function = {
        "Distance": "value",
        "InterpolationMode": (parse_colon_colon, "InterpMode"),
        "DirectDamageMultiplier": "value",
    }

    return process_key_to_parser_function(key_to_parser_function, data, log_descriptor="DistanceSetting", set_attrs=False, default_configuration={
        'target': ParseTarget.MATCH_KEY
    })

def p_armor_zones(list: list):
    armor_zone_names = []
    for elem in list:
        armor_zone_asset_path = asset_to_asset_path(elem)
        # armor zone file does not contain any front-facing information, so instead going to use the file name as a reference here
        armor_zone_name = armor_zone_asset_path.split("DA_ArmorZone_")[-1].split(".")[0] #../DA_ArmorZone_Torso.0 -> Torso
        armor_zone_names.append(armor_zone_name)
    return armor_zone_names

def p_modifiers(list: list):
    parsed_modifiers = []
    for modifier in list:
        what = parse_colon_colon(modifier["Key"])
        operator = parse_colon_colon(modifier["Value"]["ModifierType"])
        factor = modifier["Value"]["Factor"]
        parsed_modifier = {
            "what": what,
            "operator": operator,
            "value": factor
        }
        parsed_modifiers.append(parsed_modifier)
    return parsed_modifiers

def p_expansion_settings(data: dict):
    # #contains multiple float curves that utilize tangent curves. Unsure which curve is used. Harpy torso, gemini, quantum 
    # curves = asset_path_to_data(data["ExternalCurve"]["ObjectPath"])["FloatCurves"]
    # parsed_curves = []
    # for curve in curves:
    #     parsed_curve = parse_curve(curve)
    #     if parsed_curve:
    #         parsed_curves.append(parsed_curve)
    # return parsed_curves

    return True # placeholder to indicate presence of expansion settings, which is enough for now

def p_expansion_template(data: dict):
    data = asset_to_data(data)
    if 'Properties' not in data:
        return
    props = data["Properties"]
    key_to_parser_function = {
        "FinishLength": "value",
        "Type": parse_colon_colon,
        "ExpansionDistance": "value",
        "bFactorGravityIntoExpansion": "value",
        "ExpansionSettings": p_expansion_settings,
        "InitialRadius": "value",
        "FinishRadius": "value",
        "bWithCenter": "value", #crix
        "SpinRatePerCm": "value", #spiral rotation rate per cm travelled
    }
    return process_key_to_parser_function(key_to_parser_function, props, log_descriptor="ExpansionTemplate", set_attrs=False, default_configuration={
        'target': ParseTarget.MATCH_KEY
    })

def p_movement_component(data: dict):
    data = asset_to_data(data)
    if 'Properties' not in data:
        return
    key_to_parser_function = {
        "InitialSpeed": "value",
        "ExpansionTemplate": p_expansion_template,
        "TurnSpeed": "value",
        "CruiseHeightMin": "value",
        "CruiseHeightRange": "value",
        "CruiseRollSeconds": "value",
        "CruiseHeightObstacleTestStep": "value",
        "HomingClimbSpeed": "value",
        "HomingCruiseSpeed": "value",
        "HomingAttackSpeed": "value",
        "HomingClimbAcceleration": "value",
        "HomingCruiseAcceleration": "value",
        "HomingAttackAcceleration": "value",
        "HomingClimbTurnRate": "value",
        "HomingCruiseTurnRate": "value",
        "HomingAttackTurnRate": "value",
        "InitialSpeed": "value",
        "ProjectileGravityScale": "value",
        "MaxSpeed": "value",
        "ProjectileGravityScale": "value",
        "DistanceToDisableVelocityPrediction": "value",
        "bSimplifiedMovementCalculation": "value",
        "bShouldBounce": "value",
        "Bounciness": "value",
        "Friction": "value",
        "PlaneConstraintNormal": "value",
        "LaunchSpeed": "value",
        "Velocity": "value",
        "bCruiseRoll": "value",
        "bIsHomingProjectile": "value",
        "bInitialVelocityInLocalSpace": "value", #heat seeker
        "bCruiseAvoidObstacles": "value",
        "bForceSubStepping": "value",
        "bCruiseAvoidObstacles": "value",
        "bEnableCruiseMode": "value",
    }
    return process_key_to_parser_function(key_to_parser_function, data["Properties"], log_descriptor="MovementComponent", set_attrs=False, default_configuration={
        'target': ParseTarget.MATCH_KEY
    })

def p_focus_component(data: dict):
    data = asset_to_data(data)
    if 'Properties' not in data:
        return
    return data["Properties"]

def p_damage_applier(data: dict):
    data = asset_to_data(data)["Properties"]

    key_to_parser_function = {
        "TickFunction": "value",
        "DirectDamagePerSecond": "value",
        "DamageStartedAudioEvent": None,
        "DamageStopedAudioEvent": None,
        "DamageMeshFXClass": None,
    }

    parsed_data = process_key_to_parser_function(
            key_to_parser_function, data, log_descriptor="ActorClass", set_attrs=False, default_configuration={
                'target': ParseTarget.MATCH_KEY
            }
        )

    return parsed_data

def p_weapon_infos(list: list):
    # Lazy import to avoid circular dependency
    from parsers.character_module import CharacterModule

    last_weapon_module_asset_path = None
    for weapon_info in list:
        weapon_module_asset_path = asset_to_asset_path(weapon_info["WeaponModule"])
        # Ensure the path is not different to the previous one
        if last_weapon_module_asset_path is not None and weapon_module_asset_path != last_weapon_module_asset_path:
            raise ValueError(
                f"Data structure change: Multiple weapon modules with different asset paths found: {last_weapon_module_asset_path} and {weapon_module_asset_path}."
            )
        last_weapon_module_asset_path = weapon_module_asset_path

    weapon_module_ref = CharacterModule.create_from_asset_path(last_weapon_module_asset_path).to_ref()
    return weapon_module_ref

def p_physics_volume(data):
    invocs = {}
    for invoc in data["InvocationList"]:
        invoc_data = asset_to_data(invoc["Object"])["Properties"]
        fn_name = invoc["FunctionName"]
        invocs[fn_name] = invoc_data
    return invocs

def p_collision_component(data):
    data = asset_to_data(data)
    if 'Properties' not in data:
        return
    props = data["Properties"]

    key_to_parser_function = {
        "BoxExtent": "value",
        "SphereRadius": "value",
        "AreaClassOverride": None,
        "bUseSystemDefaultObstacleAreaClass": None,
        "BodyInstance": None,
        "CapsuleHalfHeight": "value",
        "CapsuleRadius": "value",
        "RelativeScale3D": "value",
        "bTraceComplexOnMove": None,
        "StaticMesh": None,
        "bHiddenInGame": None,  
        'bGenerateOverlapEvents': "value", 
        "PhysicsVolumeChangedDelegate": p_physics_volume,
    }

    return process_key_to_parser_function(key_to_parser_function, props, log_descriptor="CollisionComponent", set_attrs=False, default_configuration={
        'target': ParseTarget.MATCH_KEY
    })

def p_push_settings_class(data: dict):
    data = asset_to_data(data)
    return p_pushing_settings(data["ClassDefaultObject"])

def p_pushing_settings(data: dict):
    data = asset_to_data(data)
    if 'Properties' not in data:
        return
    else:
        return data["Properties"]

def p_camera_shake(data: dict):
    """Camera shake class -> its default object's settings and shake patterns."""
    if data is None:
        return
    default_object = asset_to_data(asset_to_data(data)["ClassDefaultObject"])

    key_to_parser_function = {
        "PriorityChangeOverTime": parse_curve,
        "bSingleInstance": "value",
        "RootShakePattern": p_camera_shake_pattern,
    }
    return process_key_to_parser_function(
        key_to_parser_function, default_object.get("Properties", {}), log_descriptor="CameraShake", set_attrs=False, default_configuration={
            'target': ParseTarget.MATCH_KEY
        }
    )

def p_camera_shake_pattern(data: dict):
    props = asset_to_data(data).get("Properties")
    if not props:
        return

    key_to_parser_function = {
        "ChildPatterns": lambda patterns: [p_camera_shake_pattern(pattern) for pattern in patterns],
        "LocationAmplitudeMultiplier": "value",
        "LocationFrequencyMultiplier": "value",
        "RotationAmplitudeMultiplier": "value",
        "RotationFrequencyMultiplier": "value",
        "X": p_camera_shake_axis,
        "Y": p_camera_shake_axis,
        "Z": p_camera_shake_axis,
        "Pitch": p_camera_shake_axis,
        "Yaw": p_camera_shake_axis,
        "Roll": p_camera_shake_axis,
        "Duration": "value",
        "BlendInTime": "value",
        "BlendOutTime": "value",
    }
    return process_key_to_parser_function(
        key_to_parser_function, props, log_descriptor="CameraShakePattern", set_attrs=False, default_configuration={
            'target': ParseTarget.MATCH_KEY
        }
    )

def p_camera_shake_axis(data: dict):
    key_to_parser_function = {
        "Amplitude": "value",
        "Frequency": "value",
        "InitialOffsetType": parse_colon_colon,
    }
    return process_key_to_parser_function(
        key_to_parser_function, data, log_descriptor="CameraShakeAxis", set_attrs=False, default_configuration={
            'target': ParseTarget.MATCH_KEY
        }
    )

def p_transf_sphere_component(data: dict):
    data = asset_to_data(data)
    if 'Properties' not in data:
        return
    props = data["Properties"]
    return {
        'SphereRadius': props.get('SphereRadius')
    }

def p_buffs(data: dict):
    parsed_buffs = []
    for buff in data:
        parsed_buff = {
            "Target": parse_colon_colon(buff["Value"]["Target"]),
            "BuffLingerTime": buff["Value"]["BuffLingerTime"]
        }

        buff_asset_path = buff["Key"]
        buff_data = p_actor_class(buff_asset_path)
        if buff_data:
            parsed_buff.update(buff_data)

        parsed_buffs.append(parsed_buff)

    return parsed_buffs

def p_buff_area_component(data: dict):
    data = asset_to_data(data)
    if 'Properties' not in data:
        return
    props = data["Properties"]
    
    key_to_parser_function = {
        "Buffs": p_buffs,
    }

    return process_key_to_parser_function(
        key_to_parser_function,
        props,
        log_descriptor="BuffAreaComponent",
        set_attrs=False
    )

def p_prevent_focus(data: dict):
    return [parse_colon_colon(elem) for elem in data]

def p_modifier(data):
    if isinstance(data, dict):
        data = asset_to_data(data)
        if 'Properties' not in data:
            return
        props = data["Properties"]
        return props["Value"]
    else:
        return data

def p_ability_classes(data: dict):
    refs = []
    for ability_class in data:
        ability_ref = Ability.create_from_asset(ability_class).to_ref()
        refs.append(ability_ref)
    return refs

def p_weapon_selectors(data: list):
    weapon_selectors = []
    for ws in data:
        tag = ws["ModuleTag"]
        if tag is None:
            continue
        module_tag_ref = ModuleTag.create_from_asset(tag).to_ref()
        weapon_selectors.append({"module_tag_ref": module_tag_ref})

    if weapon_selectors:
        return weapon_selectors
    
def p_ability_selectors(data: list):
    ability_selectors = []
    for aselector in data:
        allowed_placement_types = []
        for aptype in aselector["AllowedPlacementTypes"]:
            allowed_placement_types.append(parse_colon_colon(aptype))
        module_tags_refs = []
        for mtag in aselector["ModuleTags"]:
            module_tag_ref = ModuleTag.create_from_asset(mtag).to_ref()
            module_tags_refs.append({"module_tag_ref": module_tag_ref})
        
        ability_selector = {}
        if allowed_placement_types:
            ability_selector["allowed_placement_types"] = allowed_placement_types
        if module_tags_refs:
            ability_selector["module_tags"] = module_tags_refs
        ability_selectors.append(ability_selector)

    if ability_selectors:
        return ability_selectors
    
def p_module_tag_selector(data: list):
    module_tags_refs = []
    for elem in data:
        module_tag_ref = ModuleTag.create_from_asset(elem).to_ref()
        module_tags_refs.append({"module_tag_ref": module_tag_ref})
    return module_tags_refs
    
def p_module_tag_selector_or(data: list):
    module_tags = p_module_tag_selector(data)
    if module_tags:
        return {"list_operator": "Or", "module_tags_refs": module_tags}

def p_path_curve(data: dict):
    return parse_curve(asset_to_data(data)["Properties"])

def p_overlap_sphere(data: dict):
    props = data.get("Properties")
    if not props:
        return
    key_to_parser_function = {
        "SphereRadius": "value",
        "bGenerateOverlapEvents": "value",
        "AttachParent": None,
    }
    return process_key_to_parser_function(
        key_to_parser_function,
        props,
        log_descriptor="OverlapSphere",
        set_attrs=False
    )

def p_actor_class(data: dict):
    if type(data) is list:
        for elem in data:
            return p_actor_class(elem)
    elif type(data) is dict:
        data = asset_to_data(data)
    elif type(data) is str:
        # is an asset path
        data = asset_path_to_data(data)
    elif data is None:
        # null class reference (e.g. an unset *BuffClass) => nothing to parse
        return None
    else:
        raise ValueError(f"Invalid data format for p_actor_class: {type(data).__name__}")

    if 'ClassDefaultObject' in data:
        data = asset_to_data(data["ClassDefaultObject"])
    if 'Properties' not in data:
        return
    props = data["Properties"]

    key_to_parser_function = {
        "AreaRadius": "value",
        "AreaHalfHeight": "value",
        "AreaMeshRelativeRotation": "value",
        "DamageBuffClass": p_actor_class,
        "HealFeedbackBuffClass": p_actor_class,
        "RecipientBuffClass": p_actor_class, # PaladinsWard buff applied to recipients
        "OwnerBuffClass": p_actor_class, # PaladinsWard armor buff on owner
        "ActiveEfficiency": "value",
        "DamagePerSecond": "value", # napalm area DoT
        "SlowFeedbackBuffClass": None, # FX-only feedback buff (MeshFX/CameraFX/voiceline), no gameplay data
        "SlowChannelModifierAggregator": None, # generic BlockoutTools asset with no Properties
        "SourceHealLinkEffect": None, #vfx
        "SourceHealLinkDuration": "value",
        "MarkVictimEffect": None, #vfx
        "BoxExtent": "value",
        "HackingTime": "value", #kernel
        "Hacker": p_actor_class,
        "BuffEventStartMain": None,
        "BuffEventStop": None,
        "BuffEventStartEnemy": None,
        "BuffEventTeammate": None,
        "HackingFx": None, #kernel
        "MuzzleSocketName": None,
        "OverlayFx": None,
        "Fade Out Time": None, #implied for vfx
        "Overlay Mesh Fx": None,
        "AmmoPartToAdd": "value",
        "CounterattackAkEvent": None, #sound
        "PrimaryChannelModificator": "value",
        "CriticalDamageChance": "value",
        "CriticalDamage": "value",
        "AdditionalProgress": "value", #red alert 7%
        "bRemoveOnDestruction": None, #+5% shield boost Flanker2
        "ShieldHealth": "value",
        "ModifierFactor": "value",
        "EffectParams": None, #vfx
        "bPrivateSpotting": "value", #emma james ult
        "SpottedSoundEvent": None, #voiceline
        "bPlayActiveSoundOnSourceActor": None, #vl
        "ModuleTagsOr": (p_module_tag_selector_or, "module_tag_selector"),
        "WeaponSelectors": p_weapon_selectors,
        "AbilitySelectors": p_ability_selectors,
        "AbilityGearGrowModifier": "value",
        "Stream": "value",
        "UltimateChargeAddition": "value",
        "NiagaraSystemInstance": None,
        "NiagaraVarName_FadeOut": None,
        "NiagaraVarName_Radius": None,
        "NiagaraRadius_Titan": None,
        "NiagaraRadius_Mech": None,
        "Effect": None, #vfx
        "Regen amount": "value",
        "bIsActiveSoundEventOneShot": None, 
        "OutgoingDamageMultiplier": None, #double damage powerup has this as 1.2x, but also 2x Modifiers, so ignoring this
        "Modifier": p_modifier,
        "DurationParamName": None,
        "OvertipFX": None,
        "DeactivationSoundEvent": None,
        "ExplosionSoundEvent": None,
        "CapsuleHalfHeight": "value",
        "CapsuleRadius": "value",
        "BodyInstance": None,
        "RelativeLocation": "value",
        "UberGraphFrame": None,
        "ExplosionFX": None,
        "DropSoundEvent": None,
        "AvoidMarker": None,
        "Damage": None, # iron rain bulgasari has empty values in here, so think its unused
        "ImpactExplosionSettings": None, #FX
        "DamageContext": None,
        "MeshComponent": None,
        "ActivationSoundEvent": None,
        "StopActivationSoundEvent": None,
        "ActivationFx": None,
        "ActivationFxRotation": None,
        "RayTracingGroupId": None,
        "ReloadTimeFactor": "value",
        "Modifiers": p_modifiers,
        "MeshFX": None,
        "SocketToFX": None,
        "MeshFXClass": None,
        "StatusFXManager": None,
        "Lifetime": "value",
        "InitialLifetime": None, # duplicate to Lifetime value
        "Icon": (parse_image_asset_path, "icon_path"),
        "PreventFocusFor": p_prevent_focus,
        "CountermeasuresEffect": None, #vfx griffin
        "NewDamageDistribution": None, #contains no data, griffin
        "Min Health": "value", #griffin
        "Color": None,
        "FriendColor": None,
        "HealingHostileColor": None,
        "HealingFriendColor": None,
        "activeEfficiency": "value", #lancelot
        "ActiveEffectSocketName": None,
        "ActiveEffectFx": None,
        "ActiveSoundEventStart": None,
        "ActiveSoundEventFinish": None,
        "StatusFXManager": None,
        "ServerAttachedTime": None,
        "StackMode": parse_colon_colon,
        "AttachPoint": None,
        "BuffId": None,
        "DurationFX": None,
        "MeshFXFadeOutTime": None,
        "ProxyMeshFXClass": None,
        "ProxyMeshFXFadeOutTime": None,
        "CameraFX": None,
        "DirectDamage": "value",
        "AoeDamage": parse_curve,
        "DirectDamagePerSecond": "value",
        "AoeDamagePerSecond": parse_curve,
        "TickInterval": "value",
        "DamageExplosionSettings": None, #FX
        "Owner": None,
        "CameraFXDestroyPolicy": None,
        "Undying Buff Class": None, #used by ravana
        "Damage Reduction Quotient": "value",
        "UndyingLingerTime": "value",
        "Radius": "value",
        "Height": "value",
        "BuffAreaComponent": p_buff_area_component,
        "HealingColorDelay": None, #FX
        "HealingColorFadeOutDur": None, #FX
        "Radius": "value",
        "BuffSphereComponent": None, #lancelot, shows Me and AlliesAndMeExceptTitan as buff targets, choosing to ignore this grudgingly
        "DecalComponent": None, #cosmetic
        "ParentComponent": None, #lancelot
        "HealthComponent": None, #ares. seems to reference function to detect when health is 0, so probably for starting the animation of the gun going down
        "SceneComponent": None,
        "HitSoundEvent": None,
        "Health": "value",
        "bReplicateMovement": "value",
        "RemoteRole": None,
        "InitialLifeSpan": "value",
        "Sphere Radius": "value",
        "AimBeamFX": None, #alpha ult
        "AimGroundFX": None,
        "MainDamageBeamFX": None,
        "MainDamageGroundFX": None,
        "ColorIdParam": None,
        "ThinBeamSoundEvent": None,
        "ThickBeamSoundEvent": None,
        "VictimReactionOnSpawn": None,
        "ActiveEffect": None, #legit only Matriarch ult, contains color info so just FX
        "StackDamagePercent": "value", #purifier
        "Owner": None,
        "Exclusion": None,
        "RootComponent": None,
        "EffectColorName": None,
        "DestroyReaction": None,
        "HostileColor": None,
        "CorpseDuration": None,
        "AppearSoundEvent": None,
        "DisappearSoundEvent": None,
        "DebuffVfx": None,
        "PrimaryActorTick": None, #contains bCanEverTick=true for ravana
        "SpeedIncrement": "value", # sprint boost
        "bRegenInAbsoulute": "value", #quick repair start
        "ArmorRegenPerSecond": "value",
        "RegenInterval": "value",
        "bRemoveOnDamage": "value",
        "bRemoveOnFull": "value",
        "ArmorZonesByPriority": p_armor_zones,
        "NiagaraSystem": None,
        "ArmorRegenChannel": None,
        "ShieldRegenChannel": None,
        "PPMaterial": None, #material instance for flashbang fx
        "Field Width": "value", #energy wall
        "NeutralColor": None,
        "IgnoredActorType": None, #would include this, but its an integer code, 1 for energy wall which i presume represents allies, but not worth including guesswork
        "ShieldRegenPerSecond": "value",
        "bRegenMoreDamagedZone": "value", # interesting for mesa
        "TickInterval": "value",
        "DamageDistribution": None, #gamma beam, references blank file
        "ActiveEfficiencyPercent": "value", # fuel burn
        "DurationParam": None,
        "GroundedMeshFXs": None,
        "AttacherReactionOnAttach": None, #voiceline
        "OwnerReactionOnAttach": None,
        "WeaponFX": None,
        "CountStack": "value", #ceres
        "RequiredCharForBoost": "value",
        "MaxStacks": "value",
        "BeamFX": None, # cyclops
        "ImpactFX": None,
        "BeamSoundEvent": None,
        "EndPlayAkEvent": None,
        "BeamSoundMaxDistance": None,
        "DamageDelayTime": "value",
        "Size": None, # atrophy, has x=0, y=0, z=0 so not using
        "bOverrideScheduleSettings": "value",
        "FallingSettings": "value",
        "bAlwaysRelevant": None,
        "ActivationDelay": "value", #camouflage web
        "RootCollision": None,
        "MovementComponent": p_movement_component,
        "Mesh": None,
        "StartSoundEvent": None,
        "EndSoundEvent": None,
        "GlitchSoundEvent": None,
        "SphereVFX": None,
        "DestroyVFX": None,
        "VFXRadiusOffset": None,
        "StartImpulseHorizontal": "value",
        "StartImpulseVertical": "value",
        "PathCurve": p_path_curve,
        "DamageApplier": p_damage_applier,
        "PerModuleColliderComponent": None,
        "OpenTime": "value", #ghost turret
        "DesiredDamage": "value",
        "FocusComponent": p_focus_component,
        "PassiveWeaponComponent": None, #contains no data
        "SoundSystemComponent": None,
        "WeaponInfos": p_weapon_infos, #cant use action.attribute here because set_attrs=False below
        "WeaponInfo": (lambda weapon_info: p_weapon_infos([weapon_info]), "WeaponInfos"), #angler tesla feed drone; single entry, stored like WeaponInfos so Ability hoists it to weapon_char_module_ref
        "EnemyMaterialInstance": None,
        "FriendMaterialInstance": None,
        "bCanBeDamaged": "value",
        "ActiveRadius": "value", #minefield
        "BuffsOnHit": p_actor_class,
        "SingleExplosionSoundEvent": None,
        "FinalExplosionSoundEvent": None,
        "MineNiagaraEffect": None,
        "FinalExplosionNiagaraEffect": None,
        "ExplosionNiagaraEffect": None,
        "MineLocationEQ": None,
        "ExplosionStartSoundEvent": None, #smoke wall
        "BoxComponent": None,
        "CapsuleComponent": p_collision_component, #supressor
        "bShouldFall": "value",
        "FallingSpeed": "value",
        "MaxScanRadius": "value",
        "ScanLifetime": "value",
        "SpottingBuffClass": None,
        "DeactivationLoopSound": None, #singulators
        "CollisionComponent": p_collision_component,
        "TransfusionSphereComponent": p_transf_sphere_component,
        "spawnDuration": "value",
        "TransfusionRadius": "value",
        "TransfusionInterval": "value",
        "TransfusionSourceFx": None,
        "TransfusionSphereFx": None,
        "TransfusionRayFx": None,
        "SpawnSoundEvent": None,
        "Harpoon Shot Delay": "value", #snare
        "Snare Debuff": p_actor_class,
        "Harpoon Direct Damage": "value",
        "Snap Object Types": None,
        "Death VFX": None,
        "Snare Rope VFX": None,
        "Snare Bones": None,
        "Start Sound": None,
        "End Sound": None,
        "Tracking Radius": "value",
        "Un Tracking Offset": "value",
        "bReplicates": "value",
        "Pull Force Magnitude": "value",
        "Snare VFX": None,
        "EnemyColor": None,
        "CollisionMeshComponent": None, #nanite field vfx i think
        "DisappearNaniteFX": None,
        "TransitionTime": "value", #tyr
        "DroneMaterial": None,
        "AuraMesh": None,
        "DroneSkeletalMesh": None,
        "StartHealingSoundEvent": None,
        "StopHealingSoundEvent": None,
        "FriendlyColor": None,
        "Buff": p_actor_class,
        "BuffClass": p_actor_class, #angler tesla feed drone, shield regen on the marked ally
        "WasSpottedSoundEvent": None, #echo burst
        "SpottedSoundEvent": None,
        "bIndestructible": "value", #ares torso
        "SphereRadius": "value", #ceres torso
        "AttachParent": None,
        "bGenerateOverlapEvents": "value", #grim snare
        "AreaClassOverride": None, #tyr torso- basically empty path
        "bUseSystemDefaultObstacleAreaClass": None,
        "RelativeScale3D": "value",
        "RootVFX": None, #old camo web
        "SpeedMultiplier": "value", #matriarch nanite field
        "MaxAccelMultiplier": "value",
        "ArmorRegenPercentPerSecond": "value",
        "ShieldRegenPercentPerSecond": "value", #angler tesla feed buff
        "AbilityClasses": (p_ability_classes, "abilities_refs"), #orbital strike powerup
        "MaxAbilitiesInvocationsCount": "value",
        "ProjectileArmorDamageMult": "value",
        "ProjectileShieldDamageMult": "value",
        "bApplyMeshFxToAllModules": None,
        "SocketToFX_ColorId": None,
        "WeaponSoundComponent": None,
        "Tracker": None,
        "VfxClass": None,
        "SpecialEffect": None, #vfx
        "Buffs": p_buffs,
        "FuelPerSecond": "value",
        "AreBlockingDashAndJetpack": "value",
        "PhysicsVolumeChangedDelegate": p_physics_volume,
        "SphereHitEvent": None, #audio
        "SpawnActiveEffect": None, #muzzle vfx
        "ExplosionSettings": None, #vfx
        "OverlapHitSoundEvent": None, #audio
        "PushSettingsClass": p_push_settings_class,
        "BarrierMeshComponent": None, #mesh
        "OverlapSphere": p_overlap_sphere,
        "BeamFXSettings": None, #vfx, tesla feed beam
        "TargetPosParam": None, #vfx param
        "ShowRayParam": None, #vfx param
        "FadeOutParam": None, #vfx param
        "ConnectionOnInstigatorSoundEvent": None, #audio
        "DisconnectionOnInstigatorSoundEvent": None, #audio
        "ShoulderOffsetY": "value", #cerberus gatekeeper frame, barrier's lateral offset off the shoulder
        "bForwardDamageImpactsToOwner": "value", #gatekeeper frame barrier passes damage impacts to the owner
        "VisualMeshComponent": None, #mesh, gatekeeper frame barrier
        "AbilityReduceRate": "value", #cerberus inhibitor field, how often enemy cooldowns are extended
        "CooldownModifier": "value", #inhibitor field, seconds added to enemy ability cooldowns
        "ChargesModifier": "value", #inhibitor field
        "PulseIndex": None, #runtime state, inhibitor field's pulse counter (GetLostPulses/SetLastReduceTime)
        "Duration": "value", #ravenous guard shield, blueprint default; the ability appears to set it at spawn from its own duration (InitialDuration)
    }

    parsed_data = process_key_to_parser_function(
        key_to_parser_function, props, log_descriptor="ActorClass", set_attrs=False, default_configuration={
            'target': ParseTarget.MATCH_KEY
        }
    )

    return parsed_data