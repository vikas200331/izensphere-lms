<template>
	<div class="p-5">
		<div
			v-if="isAdmin() && !hasProviderAccount()"
			class="flex lg:items-center gap-x-2 mb-5 bg-surface-amber-1 px-3 py-2 rounded-lg text-ink-amber-6"
		>
			<span class="lucide-alert-circle size-7 md:size-4" />
			<span class="leading-5">
				{{
					__(
						'Please select a conferencing provider and add an account to the batch to create live classes.'
					)
				}}
			</span>
		</div>

		<div class="flex flex-wrap items-center justify-between gap-3">
			<div class="flex items-center gap-3">
				<div class="text-lg-semibold text-ink-gray-9">
					{{ __('Live Class') }}
				</div>
				<div
					v-if="liveClasses.data?.length"
					class="inline-flex items-center rounded-lg border border-outline-gray-2 bg-surface-gray-1 p-0.5 text-xs"
				>
					<button
						v-for="tab in scheduleTabs"
						:key="tab.value"
						type="button"
						class="px-2.5 py-1 rounded-md font-medium transition-colors"
						:class="
							scheduleFilter === tab.value
								? 'bg-white text-ink-gray-9 shadow-2xs'
								: 'text-ink-gray-6 hover:text-ink-gray-9'
						"
						@click="scheduleFilter = tab.value"
					>
						{{ __(tab.label) }} ({{ tab.count }})
					</button>
				</div>
			</div>
			<Button
				v-if="canCreateClass()"
				data-testid="live-class-add"
				@click="openLiveClassForm"
			>
				<template #prefix>
					<span class="lucide-plus h-4 w-4" />
				</template>
				<span>
					{{ __('Add') }}
				</span>
			</Button>
		</div>
		<div
			v-if="filteredClasses.length"
			class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5 mt-5"
		>
			<div
				v-for="cls in filteredClasses"
				:key="cls.name"
				class="flex flex-col border rounded-md h-full text-ink-gray-7 hover:border-outline-gray-3 p-3"
				:class="{
					'cursor-pointer': isAdmin() && cls.attendees > 0,
					'opacity-70 bg-surface-gray-1': cls.status === 'Cancelled',
				}"
				@click="
					() => {
						openAttendanceModal(cls)
					}
				"
			>
				<div class="flex items-start justify-between gap-2 mb-1">
					<div class="font-semibold text-ink-gray-9">
						{{ cls.title }}
					</div>
					<div class="flex items-center gap-1 shrink-0">
						<Badge
							v-if="cls.status === 'Cancelled'"
							theme="red"
							size="sm"
						>
							{{ __('Cancelled') }}
						</Badge>
						<Badge
							v-else-if="cls.recurrence_group"
							theme="blue"
							size="sm"
						>
							{{ cls.repeat_frequency || __('Recurring') }}
							<span v-if="cls.occurrence_index"> #{{ cls.occurrence_index }}</span>
						</Badge>
					</div>
				</div>
				<div class="short-introduction">
					{{ cls.description }}
				</div>
				<div class="mt-auto space-y-3">
					<div class="flex items-center gap-x-2">
						<span class="lucide-calendar w-4 h-4" />
						<span>
							{{ dayjs(cls.date).format('DD MMMM YYYY') }}
						</span>
					</div>
					<div class="flex items-center gap-x-2">
						<span class="lucide-clock w-4 h-4" />
						<span>
							{{ dayjs(getClassStart(cls)).format('hh:mm A') }} -
							{{ dayjs(getClassEnd(cls)).format('hh:mm A') }}
							<span v-if="cls.timezone" class="text-xs text-ink-gray-5">
								({{ cls.timezone }})
							</span>
						</span>
					</div>
					<div
						v-if="cls.status !== 'Cancelled' && canAccessClass(cls) && cls.join_url"
						class="flex items-center gap-x-2 text-ink-gray-9 mt-auto"
					>
						<a
							v-if="isAdmin()"
							:href="safeUrl(cls.start_url || cls.join_url)"
							v-external
							@click.stop
							class="cursor-pointer inline-flex items-center justify-center gap-2 transition-colors focus:outline-none text-ink-gray-8 bg-surface-gray-2 hover:bg-surface-gray-3 active:bg-surface-gray-4 focus-visible:ring focus-visible:ring-outline-gray-3 h-7 text-base px-2 rounded"
							:class="cls.join_url ? 'w-full' : 'w-1/2'"
						>
							<span class="lucide-monitor h-4 w-4" />
							{{ __('Start') }}
						</a>
						<a
							:href="safeUrl(cls.join_url)"
							v-external
							@click.stop
							class="w-full cursor-pointer inline-flex items-center justify-center gap-2 transition-colors focus:outline-none text-ink-gray-8 bg-surface-gray-2 hover:bg-surface-gray-3 active:bg-surface-gray-4 focus-visible:ring focus-visible:ring-outline-gray-3 h-7 text-base px-2 rounded"
						>
							<span class="lucide-video h-4 w-4" />
							{{ __('Join') }}
						</a>
					</div>
					<Tooltip
						v-else-if="cls.status !== 'Cancelled' && hasClassEnded(cls)"
						:text="__('This class has ended')"
						placement="right"
					>
						<div class="flex items-center gap-x-2 text-ink-amber-6 w-fit">
							<span class="lucide-info w-4 h-4" />
							<span>
								{{ __('Ended') }}
							</span>
						</div>
					</Tooltip>

					<div
						v-if="isAdmin() && cls.status !== 'Cancelled' && !hasClassEnded(cls)"
						class="flex items-center gap-2 pt-2 border-t border-outline-gray-1"
						@click.stop
					>
						<Button
							size="sm"
							variant="outline"
							class="flex-1"
							data-testid="live-class-reschedule"
							@click="openRescheduleModal(cls)"
						>
							{{ __('Reschedule') }}
						</Button>
						<Button
							size="sm"
							variant="outline"
							theme="red"
							class="flex-1"
							data-testid="live-class-cancel"
							@click="openCancelModal(cls)"
						>
							{{ __('Cancel') }}
						</Button>
					</div>
				</div>
			</div>
		</div>
		<div v-else class="text-ink-gray-7 mt-5">
			{{ __('No live classes scheduled') }}
		</div>
	</div>

	<LiveClassAttendance
		v-if="showAttendance"
		v-model="showAttendance"
		:live_class="attendanceFor"
	/>

	<!-- Reschedule Dialog -->
	<Dialog v-model="showReschedule" :options="{ title: __('Reschedule Live Class') }">
		<template #body-content>
			<div class="space-y-4">
				<FormControl
					v-model="rescheduleForm.date"
					type="date"
					:label="__('Date')"
					:required="true"
				/>
				<FormControl
					v-model="rescheduleForm.time"
					type="time"
					:label="__('Time')"
					:required="true"
				/>
				<FormControl
					v-model="rescheduleForm.duration"
					type="number"
					:label="__('Duration (in minutes)')"
					:required="true"
				/>
			</div>
		</template>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button variant="ghost" @click="showReschedule = false">
					{{ __('Close') }}
				</Button>
				<Button
					variant="solid"
					:loading="rescheduleResource.loading"
					@click="confirmReschedule"
				>
					{{ __('Save') }}
				</Button>
			</div>
		</template>
	</Dialog>

	<!-- Cancel Dialog -->
	<Dialog v-model="showCancel" :options="{ title: __('Cancel Live Class') }">
		<template #body-content>
			<p class="text-sm text-ink-gray-7">
				{{
					__(
						'Are you sure you want to cancel "{0}" on {1}? This will remove the calendar event for this session.',
						[cancelTarget?.title, cancelTarget?.date]
					)
				}}
			</p>
		</template>
		<template #actions>
			<div class="flex justify-end gap-2">
				<Button variant="ghost" @click="showCancel = false">
					{{ __('Keep Session') }}
				</Button>
				<Button
					variant="solid"
					theme="red"
					:loading="cancelResource.loading"
					@click="confirmCancel"
				>
					{{ __('Cancel Session') }}
				</Button>
			</div>
		</template>
	</Dialog>
</template>
<script setup>
// TODO(a11y): the class card is click-activated — it opens the attendance
// modal — but carries nested Start/Join anchors, so it cannot become a
// <button> without invalid nesting. Reaching it by keyboard needs a dedicated
// action control, which is a redesign rather than an attribute.
import {
	Badge,
	Button,
	createListResource,
	createResource,
	Dialog,
	FormControl,
	toast,
	Tooltip,
} from 'frappe-ui'
import { computed, inject, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { formatTime } from '@/utils/'
import { openBatchForm } from '@/composables/useBatchForms'
import LiveClassAttendance from '@/components/Modals/LiveClassAttendance.vue'
import { safeUrl } from '@/utils/safeUrl'

const user = inject('$user')
const route = useRoute()
const router = useRouter()
const dayjs = inject('$dayjs')
const readOnlyMode = window.read_only_mode
const showAttendance = ref(false)
const attendanceFor = ref(null)
const scheduleFilter = ref('upcoming')
const showReschedule = ref(false)
const showCancel = ref(false)
const cancelTarget = ref(null)
const rescheduleForm = reactive({
	name: '',
	date: '',
	time: '',
	duration: 60,
})

const props = defineProps({
	batch: {
		type: Object,
		required: true,
	},
})

// The `cache` key is what lets LiveClassForm refresh this list after a create
// without a prop or a defineModel between them: it looks the instance up by
// this exact key (getCachedListResource) rather than constructing one, so the
// options below stay authoritative. Keep the key in step with the form's.
const liveClasses = createListResource({
	doctype: 'LMS Live Class',
	cache: ['liveClasses', props.batch.data?.name],
	filters: {
		batch_name: props.batch.data?.name,
	},
	fields: [
		'name',
		'title',
		'description',
		'time',
		'date',
		'duration',
		'timezone',
		'status',
		'repeat_frequency',
		'recurrence_group',
		'occurrence_index',
		'attendees',
		'start_url',
		'join_url',
		'owner',
		'conferencing_provider',
		'batch_name',
	],
	orderBy: 'date asc, time asc',
	pageLength: 200,
	auto: true,
})

const openLiveClassForm = () => {
	openBatchForm(router, 'NewLiveClass', props.batch.data?.name, route.hash)
}

const hasProviderAccount = () => {
	const data = props.batch.data
	if (data?.conferencing_provider === 'Zoom' && data?.zoom_account) return true
	if (
		data?.conferencing_provider === 'Google Meet' &&
		data?.google_meet_account
	)
		return true
	return false
}

const canCreateClass = () => {
	if (readOnlyMode) return false
	if (!hasProviderAccount()) return false
	return isAdmin()
}

const isAdmin = () => {
	return (
		user.data?.is_moderator ||
		user.data?.is_evaluator ||
		user.data?.is_system_manager ||
		user.data?.is_instructor
	)
}

const isUpcoming = (cls) => {
	return cls.status !== 'Cancelled' && !hasClassEnded(cls)
}

const scheduleTabs = computed(() => {
	const all = liveClasses.data || []
	const upcomingCount = all.filter((c) => isUpcoming(c)).length
	const cancelledCount = all.filter((c) => c.status === 'Cancelled').length
	return [
		{ label: 'Upcoming', value: 'upcoming', count: upcomingCount },
		{ label: 'All', value: 'all', count: all.length },
		{ label: 'Cancelled', value: 'cancelled', count: cancelledCount },
	]
})

const filteredClasses = computed(() => {
	const all = liveClasses.data || []
	if (scheduleFilter.value === 'upcoming') {
		return all.filter((c) => isUpcoming(c))
	}
	if (scheduleFilter.value === 'cancelled') {
		return all.filter((c) => c.status === 'Cancelled')
	}
	return all
})

const rescheduleResource = createResource({
	url: 'lms.lms.doctype.lms_live_class.lms_live_class.reschedule_live_class',
	onSuccess() {
		toast.success(__('Live class rescheduled.'))
		showReschedule.value = false
		liveClasses.reload()
	},
	onError(err) {
		toast.error(err.messages?.[0] || err)
	},
})

const cancelResource = createResource({
	url: 'lms.lms.doctype.lms_live_class.lms_live_class.cancel_live_class',
	onSuccess() {
		toast.success(__('Live class cancelled.'))
		showCancel.value = false
		liveClasses.reload()
	},
	onError(err) {
		toast.error(err.messages?.[0] || err)
	},
})

const openRescheduleModal = (cls) => {
	rescheduleForm.name = cls.name
	rescheduleForm.date = cls.date
	rescheduleForm.time = cls.time?.slice(0, 5) || ''
	rescheduleForm.duration = cls.duration
	showReschedule.value = true
}

const confirmReschedule = () => {
	rescheduleResource.submit({
		name: rescheduleForm.name,
		date: rescheduleForm.date,
		time: rescheduleForm.time,
		duration: rescheduleForm.duration,
	})
}

const openCancelModal = (cls) => {
	cancelTarget.value = cls
	showCancel.value = true
}

const confirmCancel = () => {
	if (!cancelTarget.value) return
	cancelResource.submit({ name: cancelTarget.value.name })
}

const canAccessClass = (cls) => {
	if (cls.date < dayjs().format('YYYY-MM-DD')) return false
	if (cls.date > dayjs().format('YYYY-MM-DD')) return false
	if (hasClassEnded(cls)) return false
	return true
}

const getClassStart = (cls) => {
	return new Date(`${cls.date}T${cls.time}`)
}

const getClassEnd = (cls) => {
	const classStart = getClassStart(cls)
	return new Date(classStart.getTime() + cls.duration * 60000)
}

const hasClassEnded = (cls) => {
	const classEnd = getClassEnd(cls)
	const now = new Date()
	return now > classEnd
}

const openAttendanceModal = (cls) => {
	if (!isAdmin()) return
	if (cls.attendees <= 0) return
	attendanceFor.value = cls
	showAttendance.value = true
}
</script>
<style>
.short-introduction {
	display: -webkit-box;
	-webkit-line-clamp: 2;
	-webkit-box-orient: vertical;
	text-overflow: ellipsis;
	width: 100%;
	overflow: hidden;
	margin: 0.25rem 0 1.5rem;
	line-height: 1.5;
}
</style>
